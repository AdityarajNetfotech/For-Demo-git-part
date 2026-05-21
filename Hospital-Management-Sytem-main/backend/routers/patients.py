"""Patient CRUD + timeline + prescriptions/claims sub-resources."""
import uuid
import random
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, get_active_hospital_id, require_roles, write_audit, get_client_ip
from models import PatientIn, PatientUpdate, PrescriptionIn, ClaimIn

router = APIRouter()

@router.get("/patients")
async def list_patients(request: Request, user=Depends(get_current_user)):
    if user.get("role") == "patient":
        pid = user.get("linked_patient_id")
        if not pid:
            return []
        p = await db.patients.find_one({"id": pid}, {"_id": 0})
        return [p] if p else []
    hid = get_active_hospital_id(request, user)
    return await db.patients.find({"hospital_id": hid}, {"_id": 0}).sort("created_at", -1).to_list(500)

@router.post("/patients")
async def create_patient(body: PatientIn, request: Request, user=Depends(require_roles("receptionist","doctor","nurse","hospital_admin","super_admin"))):
    hid = get_active_hospital_id(request, user)
    count = await db.patients.count_documents({})
    doc = body.model_dump()
    doc["id"] = str(uuid.uuid4())
    doc["uhid"] = f"UH{2026000 + count + 100}"
    doc["hospital_id"] = hid
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.patients.insert_one(doc)
    doc.pop("_id", None)
    await write_audit(user["username"], "CREATE patient", target=doc["uhid"], ip=get_client_ip(request), hospital_id=hid)
    # Fire-and-forget webhook
    try:
        from routers.webhooks import emit_event
        await emit_event("patient.created", {
            "resourceType": "Patient", "id": doc["id"],
            "identifier": [{"system": "https://meridian-hms/uhid", "value": doc["uhid"]}],
            "name": [{"text": doc["name"]}],
            "gender": (doc.get("gender") or "unknown").lower(),
            "active": True,
        }, hospital_id=hid)
    except Exception as e:
        from core import logger as _log
        _log.warning(f"emit_event(patient.created) failed for {doc.get('uhid')}: {e}")
    return doc

@router.get("/patients/{pid}")
async def get_patient(pid: str, request: Request, user=Depends(get_current_user)):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if user.get("role") == "patient" and user.get("linked_patient_id") != pid:
        raise HTTPException(403, "Forbidden")
    await write_audit(user["username"], "VIEW patient", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return p

@router.put("/patients/{pid}")
async def update_patient(pid: str, body: PatientUpdate, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin","receptionist"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "No fields to update")
    res = await db.patients.update_one({"id": pid}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(404, "Patient not found")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    await write_audit(user["username"], "UPDATE patient", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return p

@router.delete("/patients/{pid}")
async def delete_patient(pid: str, request: Request, user=Depends(require_roles("hospital_admin","super_admin"))):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    res = await db.patients.delete_one({"id": pid})
    if res.deleted_count == 0:
        raise HTTPException(404, "Patient not found")
    await write_audit(user["username"], "DELETE patient", target=(p or {}).get("uhid", pid), ip=get_client_ip(request))
    return {"ok": True}

@router.get("/patients/{pid}/timeline")
async def patient_timeline(pid: str, request: Request, user=Depends(get_current_user)):
    if user.get("role") == "patient" and user.get("linked_patient_id") != pid:
        raise HTTPException(403, "Forbidden")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    visits = await db.opd_visits.find({"patient_id": pid}, {"_id": 0}).sort("created_at", -1).to_list(50)
    prescriptions = await db.prescriptions.find({"patient_id": pid}, {"_id": 0}).sort("date", -1).to_list(100)
    claims = await db.claims.find({"patient_id": pid}, {"_id": 0}).sort("submitted", -1).to_list(100)
    rng = random.Random(hash(pid) % 10000)
    vitals_history = [
        {"date": (datetime.now(timezone.utc) - timedelta(days=i)).date().isoformat(),
         "bp_sys": rng.randint(110,140), "hr": rng.randint(65,95), "temp": round(rng.uniform(97.2,100.4),1)}
        for i in range(7, 0, -1)
    ]
    for rx in prescriptions:
        if "duration" not in rx:
            rx["duration"] = f"{rx.get('duration_days', 7)} days"
    await write_audit(user["username"], "VIEW timeline", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return {"patient": p, "visits": visits, "prescriptions": prescriptions, "claims": claims, "vitals_history": vitals_history}

@router.post("/patients/{pid}/prescriptions")
async def add_prescription(pid: str, body: PrescriptionIn, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    rx = {
        "id": f"RX-{random.randint(10000,99999)}",
        "patient_id": pid, "patient_uhid": p["uhid"],
        "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
        "drug": body.drug, "dose": body.dose, "frequency": body.frequency,
        "duration_days": body.duration_days,
        "prescribed_by": body.prescribed_by or user.get("name") or user["username"],
        "date": datetime.now(timezone.utc).date().isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.prescriptions.insert_one(rx)
    rx.pop("_id", None)
    await write_audit(user["username"], "CREATE prescription", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"), meta={"drug": body.drug})
    try:
        from routers.webhooks import emit_event
        await emit_event("prescription.created", {
            "resourceType": "MedicationRequest", "id": rx["id"],
            "subject": {"reference": f"Patient/{pid}"},
            "medicationCodeableConcept": {"text": f"{body.drug} {body.dose}"},
            "dosageInstruction": [{"text": f"{body.frequency} for {body.duration_days} days"}],
            "authoredOn": rx["date"],
        }, hospital_id=p.get("hospital_id"))
    except Exception as e:
        from core import logger as _log
        _log.warning(f"emit_event(prescription.created) failed for {rx.get('id')}: {e}")
    return rx

@router.post("/patients/{pid}/claims")
async def add_claim(pid: str, body: ClaimIn, request: Request, user=Depends(require_roles("insurance","hospital_admin","super_admin","receptionist"))):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    cl = {
        "id": f"CL-{random.randint(9000,9999)}",
        "patient_id": pid, "patient_uhid": p["uhid"], "patient_name": p["name"],
        "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
        "tpa": body.tpa, "amount": body.amount, "status": body.status,
        "submitted": datetime.now(timezone.utc).date().isoformat(),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.claims.insert_one(cl)
    cl.pop("_id", None)
    await write_audit(user["username"], "CREATE claim", target=cl["id"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"), meta={"amount": body.amount})
    return cl
