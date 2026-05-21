"""Patient self-service portal endpoints + consent management."""
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, write_audit, get_client_ip
from models import ConsentToggleIn

router = APIRouter()

@router.get("/me/patient")
async def me_patient(user=Depends(get_current_user)):
    pid = user.get("linked_patient_id")
    if not pid:
        return {"patient": None}
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    return {"patient": p}

@router.get("/me/lab-reports")
async def me_lab_reports(request: Request, user=Depends(get_current_user)):
    """Optimized: returns lab reports with attachment_count only (no heavy attachments[] array).
    Frontend must call /me/lab-reports/{order_id}/attachments to load attachments lazily."""
    pid = user.get("linked_patient_id")
    if not pid and user.get("role") != "patient":
        return []
    p = await db.patients.find_one({"id": pid}, {"_id": 0}) if pid else None
    if not p:
        return []
    rows = await db.lab_results.find(
        {"patient_uhid": p["uhid"], "status": {"$in": ["Dispatched", "Verified"]}},
        {"_id": 0}
    ).sort("ordered_at", -1).to_list(100)
    for r in rows:
        r["attachment_count"] = await db.lab_attachments.count_documents({"order_id": r["order_id"], "is_deleted": False})
    return rows

@router.get("/me/lab-reports/{order_id}/attachments")
async def me_lab_report_attachments(order_id: str, request: Request, user=Depends(get_current_user)):
    """Lazy-load attachments for one of the patient's own dispatched lab reports."""
    pid = user.get("linked_patient_id")
    if not pid:
        raise HTTPException(403, "Forbidden")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    lab = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not p or not lab or lab.get("patient_uhid") != p["uhid"] or lab.get("status") not in ("Verified", "Dispatched"):
        raise HTTPException(403, "Forbidden")
    rows = await db.lab_attachments.find({"order_id": order_id, "is_deleted": False}, {"_id": 0}).to_list(50)
    await write_audit(user["username"], "VIEW lab attachments", target=order_id, ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return rows

# ───────── Consent (DPDP) ─────────
@router.get("/consent/{pid}")
async def get_consent(pid: str, user=Depends(get_current_user)):
    rows = await db.consents.find({"patient_id": pid}, {"_id": 0}).to_list(50)
    if not rows:
        rows = [
            {"id": "c1", "patient_id": pid, "scope": "Lab results", "granted_to": "Treating Doctor",  "granted": True,  "ts": datetime.now(timezone.utc).isoformat()},
            {"id": "c2", "patient_id": pid, "scope": "Prescriptions","granted_to": "Pharmacy",        "granted": True,  "ts": datetime.now(timezone.utc).isoformat()},
            {"id": "c3", "patient_id": pid, "scope": "Insurance claims","granted_to": "TPA Network",  "granted": True,  "ts": datetime.now(timezone.utc).isoformat()},
            {"id": "c4", "patient_id": pid, "scope": "Research / De-identified","granted_to": "Hospital R&D", "granted": False, "ts": datetime.now(timezone.utc).isoformat()},
        ]
    return rows

@router.post("/consent/{pid}/toggle")
async def toggle_consent(pid: str, body: ConsentToggleIn, request: Request, user=Depends(get_current_user)):
    rec = {
        "id": body.consent_id, "patient_id": pid, "granted": body.granted,
        "actioned_by": user["username"], "ts": datetime.now(timezone.utc).isoformat(),
    }
    await db.consents.update_one({"id": body.consent_id, "patient_id": pid}, {"$set": rec}, upsert=True)
    await write_audit(user["username"], f"CONSENT {'GRANT' if body.granted else 'REVOKE'}", target=f"{pid}/{body.consent_id}", ip=get_client_ip(request))
    return rec
