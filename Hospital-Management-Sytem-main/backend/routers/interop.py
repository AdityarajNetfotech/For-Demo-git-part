"""FHIR R4 export + ePrescription QR codes + QR-based pharmacy dispense.

FHIR — minimal bundle: Patient, Observation (latest vitals), MedicationRequest (prescriptions),
DiagnosticReport (lab results). Not a full FHIR server; just enough for cross-hospital
interoperability handoff.

QR — signed payload encoded into a QR PNG. Pharmacist scans → POST /rx-queue/dispense-by-qr
which validates HMAC and dispenses via existing FEFO logic.
"""
import io
import json
import hmac
import hashlib
import base64
import time
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
import qrcode

from typing import Optional
from core import db, get_current_user, require_roles, write_audit, get_client_ip, URL_SIGNING_KEY, logger

router = APIRouter()

# ───────── FHIR R4 Bundle ─────────
def _fhir_patient(p: dict) -> dict:
    name_parts = (p.get("name") or "").split(" ", 1)
    given = name_parts[0] if name_parts else ""
    family = name_parts[1] if len(name_parts) > 1 else ""
    return {
        "resourceType": "Patient",
        "id": p["id"],
        "identifier": [
            {"system": "https://meridian-hms/uhid", "value": p.get("uhid","")},
        ],
        "active": p.get("status") != "Discharged",
        "name": [{"given": [given], "family": family, "text": p.get("name","")}],
        "telecom": [{"system": "phone", "value": p.get("phone",""), "use": "mobile"}] if p.get("phone") else [],
        "gender": (p.get("gender","") or "unknown").lower(),
        "extension": [
            {"url": "https://meridian-hms/blood-group", "valueString": p.get("blood_group","")},
            {"url": "https://meridian-hms/allergies",   "valueString": p.get("allergies","")},
        ],
    }

def _fhir_observation_vitals(p: dict, v: dict) -> dict:
    return {
        "resourceType": "Observation",
        "id": v["id"],
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "vital-signs"}]}],
        "code": {"coding": [{"system": "http://loinc.org", "code": "85353-1", "display": "Vital signs panel"}]},
        "subject": {"reference": f"Patient/{p['id']}"},
        "effectiveDateTime": v.get("ts"),
        "component": [
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8480-6", "display": "Systolic BP"}]},
             "valueQuantity": {"value": v.get("bp_sys"), "unit": "mmHg"}},
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8462-4", "display": "Diastolic BP"}]},
             "valueQuantity": {"value": v.get("bp_dia"), "unit": "mmHg"}},
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8867-4", "display": "Heart rate"}]},
             "valueQuantity": {"value": v.get("hr"), "unit": "/min"}},
            {"code": {"coding": [{"system": "http://loinc.org", "code": "8310-5", "display": "Body temperature"}]},
             "valueQuantity": {"value": v.get("temp"), "unit": "°F"}},
            {"code": {"coding": [{"system": "http://loinc.org", "code": "59408-5", "display": "SpO2"}]},
             "valueQuantity": {"value": v.get("spo2"), "unit": "%"}},
        ],
    }

def _fhir_medication_request(p: dict, rx: dict) -> dict:
    return {
        "resourceType": "MedicationRequest",
        "id": rx["id"],
        "status": "completed" if rx.get("dispensed") else "active",
        "intent": "order",
        "subject": {"reference": f"Patient/{p['id']}"},
        "authoredOn": rx.get("date"),
        "requester": {"display": rx.get("prescribed_by","")},
        "medicationCodeableConcept": {"text": f"{rx.get('drug','')} {rx.get('dose','')}".strip()},
        "dosageInstruction": [{
            "text": f"{rx.get('frequency','')} for {rx.get('duration_days', 7)} days",
            "timing": {"repeat": {"frequency": 1, "period": 1, "periodUnit": "d"}},
        }],
    }

def _fhir_diagnostic_report(p: dict, lab: dict) -> dict:
    res = {
        "resourceType": "DiagnosticReport",
        "id": lab["id"],
        "status": "final" if lab.get("status") in ("Verified", "Dispatched") else "preliminary",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "RAD" if "CT" in lab.get("test","") or "MRI" in lab.get("test","") or "X-Ray" in lab.get("test","") else "LAB"}]}],
        "code": {"text": lab.get("test","")},
        "subject": {"reference": f"Patient/{p['id']}"},
        "effectiveDateTime": lab.get("ordered_at"),
        "issued": lab.get("dispatched_at") or lab.get("verified_at") or lab.get("ordered_at"),
        "conclusion": lab.get("impression") or lab.get("findings") or lab.get("ai_triage", ""),
    }
    if lab.get("ai_diagnosis"):
        res["extension"] = [{
            "url": "https://meridian-hms/ai-diagnosis",
            "extension": [
                {"url": "top_finding",   "valueString": lab["ai_diagnosis"].get("top_finding","")},
                {"url": "urgency",       "valueString": lab["ai_diagnosis"].get("urgency","")},
                {"url": "confidence_pct","valueInteger": int(lab["ai_diagnosis"].get("confidence_pct", 0))},
                {"url": "model",         "valueString": lab["ai_diagnosis"].get("model","")},
                {"url": "acknowledged",  "valueBoolean": bool(lab["ai_diagnosis"].get("acknowledged_by"))},
            ],
        }]
    return res

@router.get("/patients/{pid}/fhir")
async def patient_fhir(pid: str, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin","insurance"))):
    """Export the patient's clinical record as a FHIR R4 Bundle (transaction).
    Useful for cross-hospital handoff."""
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    vitals = await db.vitals.find({"patient_id": pid}, {"_id": 0}).sort("ts", -1).to_list(5)
    rx = await db.prescriptions.find({"patient_id": pid}, {"_id": 0}).sort("date", -1).to_list(50)
    lab = await db.lab_results.find({"patient_uhid": p["uhid"]}, {"_id": 0}).sort("ordered_at", -1).to_list(50)

    entries = [{"fullUrl": f"urn:uuid:{p['id']}", "resource": _fhir_patient(p)}]
    for v in vitals:
        entries.append({"fullUrl": f"urn:uuid:{v['id']}", "resource": _fhir_observation_vitals(p, v)})
    for r in rx:
        entries.append({"fullUrl": f"urn:uuid:{r['id']}", "resource": _fhir_medication_request(p, r)})
    for l in lab:
        entries.append({"fullUrl": f"urn:uuid:{l['id']}", "resource": _fhir_diagnostic_report(p, l)})

    bundle = {
        "resourceType": "Bundle",
        "id": f"hms-export-{p['uhid']}-{int(datetime.now(timezone.utc).timestamp())}",
        "type": "collection",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "meta": {"profile": ["http://hl7.org/fhir/StructureDefinition/Bundle"], "source": "Meridian HMS"},
        "entry": entries,
    }
    await write_audit(user["username"], "EXPORT fhir", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return bundle

# ───────── ePrescription QR ─────────
def _sign_rx(rx_id: str) -> dict:
    exp = int(time.time()) + 7 * 24 * 3600  # 7-day TTL
    payload = f"rx:{rx_id}:{exp}".encode()
    sig = hmac.new(URL_SIGNING_KEY.encode(), payload, hashlib.sha256).digest()
    return {
        "rx_id": rx_id, "exp": exp,
        "sig": base64.urlsafe_b64encode(sig).decode().rstrip("="),
        "iss": "meridian-hms", "ver": 1,
    }

def _verify_rx(payload: dict) -> bool:
    if payload.get("ver") != 1:
        return False
    if int(payload.get("exp", 0)) < int(time.time()):
        return False
    expected = hmac.new(URL_SIGNING_KEY.encode(), f"rx:{payload['rx_id']}:{payload['exp']}".encode(), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).decode().rstrip("=")
    return hmac.compare_digest(expected_b64, payload.get("sig",""))

@router.get("/prescriptions/{rx_id}/qr")
async def prescription_qr(rx_id: str, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin","patient"))):
    """Returns a PNG QR code with a signed JSON payload for the prescription.
    Patient role can only retrieve their own. Pharmacy scans this to dispense."""
    rx = await db.prescriptions.find_one({"id": rx_id}, {"_id": 0})
    if not rx:
        raise HTTPException(404, "Prescription not found")
    if user.get("role") == "patient":
        pid = user.get("linked_patient_id")
        if not pid or rx.get("patient_id") != pid:
            raise HTTPException(403, "Forbidden")
    payload = _sign_rx(rx_id)
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=2)
    qr.add_data(json.dumps(payload, separators=(",", ":")))
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0f172a", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png", headers={
        "Cache-Control": "private, max-age=300",
    })

@router.get("/prescriptions/{rx_id}/qr-payload")
async def prescription_qr_payload(rx_id: str, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin","patient","pharmacist"))):
    """Returns the same signed payload as JSON (for clients that want to render the QR themselves
    or for testing). Pharmacist can use this to validate a scan without re-fetching the QR image."""
    rx = await db.prescriptions.find_one({"id": rx_id}, {"_id": 0})
    if not rx:
        raise HTTPException(404, "Prescription not found")
    if user.get("role") == "patient":
        pid = user.get("linked_patient_id")
        if not pid or rx.get("patient_id") != pid:
            raise HTTPException(403, "Forbidden")
    return _sign_rx(rx_id)

class DispenseByQRIn(BaseModel):
    qr_payload: dict
    quantity: int = 1

@router.post("/rx-queue/dispense-by-qr")
async def dispense_by_qr(body: DispenseByQRIn, request: Request, user=Depends(require_roles("pharmacist","hospital_admin","super_admin"))):
    """Pharmacy dispenses by scanning the QR. Validates HMAC + delegates to the FEFO dispense logic."""
    if not _verify_rx(body.qr_payload):
        raise HTTPException(401, "Invalid or expired QR signature")
    rx_id = body.qr_payload.get("rx_id")
    rx = await db.prescriptions.find_one({"id": rx_id}, {"_id": 0})
    if not rx:
        raise HTTPException(404, "Prescription not found")
    if rx.get("dispensed"):
        raise HTTPException(400, "Already dispensed")
    # Delegate to FEFO dispense (inline copy — avoid circular import)
    drug_token = rx["drug"].split()[0].lower()
    items = await db.pharmacy.find({}, {"_id": 0}).to_list(500)
    matched = [i for i in items if drug_token in i["name"].lower()]
    matched.sort(key=lambda x: x["expiry_date"])
    if not matched:
        raise HTTPException(400, f"No stock for {rx['drug']}")
    item = matched[0]
    if item["stock"] < body.quantity:
        raise HTTPException(400, "Insufficient stock")
    await db.pharmacy.update_one({"id": item["id"]}, {"$inc": {"stock": -body.quantity}})
    await db.prescriptions.update_one({"id": rx["id"]}, {"$set": {
        "dispensed": True, "dispensed_by": user["username"],
        "dispensed_at": datetime.now(timezone.utc).isoformat(),
        "dispensed_item_sku": item["sku"], "dispensed_via": "qr",
    }})
    import uuid as _uuid
    await db.dispense_logs.insert_one({
        "id": str(_uuid.uuid4()), "item_id": item["id"], "item_name": item["name"],
        "quantity": body.quantity, "patient_id": rx.get("patient_id"),
        "prescription_id": rx["id"], "dispensed_by": user["username"],
        "method": "qr",
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    await write_audit(user["username"], "DISPENSE Rx (QR)", target=f"{rx['patient_uhid']} {rx['drug']}", ip=get_client_ip(request), hospital_id=rx.get("hospital_id"))
    return {"ok": True, "drug": rx["drug"], "item_used": item["name"], "batch": item["batch_no"], "expiry": item["expiry_date"], "remaining_stock": item["stock"] - body.quantity, "method": "qr"}

# ───────── FHIR Inbound — Bundle/$transaction ─────────
import secrets
from fastapi import Header

class APIKeyIssueIn(BaseModel):
    name: str  # human label e.g. "Aurora Specialty Hospital - prod"
    purpose: str = "fhir_inbound"

@router.post("/fhir/api-keys")
async def issue_fhir_api_key(body: APIKeyIssueIn, request: Request, user=Depends(require_roles("super_admin","hospital_admin"))):
    """Issue an API key for a partner system to POST FHIR Bundles."""
    key = "fhirk_" + secrets.token_urlsafe(32)
    rec = {
        "id": f"K-{secrets.token_hex(4)}",
        "key_hash": hashlib.sha256(key.encode()).hexdigest(),
        "name": body.name, "purpose": body.purpose,
        "issued_by": user["username"], "active": True,
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "last_used_at": None, "use_count": 0,
    }
    await db.fhir_api_keys.insert_one(rec)
    rec.pop("_id", None); rec.pop("key_hash", None)
    await write_audit(user["username"], "ISSUE fhir-api-key", target=rec["id"], ip=get_client_ip(request))
    return {**rec, "api_key": key, "warning": "This is the only time the key will be shown."}

@router.get("/fhir/api-keys")
async def list_fhir_api_keys(user=Depends(require_roles("super_admin","hospital_admin"))):
    return await db.fhir_api_keys.find({}, {"_id": 0, "key_hash": 0}).to_list(100)

async def _validate_api_key(api_key: Optional[str]) -> Optional[dict]:
    if not api_key or not api_key.startswith("fhirk_"):
        return None
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()
    rec = await db.fhir_api_keys.find_one({"key_hash": key_hash, "active": True}, {"_id": 0})
    if not rec:
        return None
    await db.fhir_api_keys.update_one(
        {"id": rec["id"]},
        {"$set": {"last_used_at": datetime.now(timezone.utc).isoformat()}, "$inc": {"use_count": 1}}
    )
    return rec

@router.post("/fhir")
async def fhir_inbound(request: Request, x_api_key: Optional[str] = Header(None)):
    """Inbound FHIR Bundle/$transaction — accepts a Bundle of Patient/Observation/MedicationRequest
    resources from partner systems and creates/upserts them locally.
    Auth: X-API-Key header (issued via /fhir/api-keys)."""
    key_rec = await _validate_api_key(x_api_key)
    if not key_rec:
        raise HTTPException(401, "Invalid or missing X-API-Key")
    bundle = await request.json()
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise HTTPException(400, "Body must be a FHIR Bundle")

    counts = {"Patient": 0, "Observation": 0, "MedicationRequest": 0, "skipped": 0, "errors": 0}
    created_ids = []

    for entry in bundle.get("entry", []):
        res = entry.get("resource", {})
        rt = res.get("resourceType")
        try:
            if rt == "Patient":
                # Pick UHID from identifier if present, else generate
                uhid = None
                for idn in res.get("identifier", []):
                    if "uhid" in idn.get("system", "").lower():
                        uhid = idn.get("value"); break
                if not uhid:
                    uhid = f"UH-EXT-{secrets.token_hex(3).upper()}"
                existing = await db.patients.find_one({"uhid": uhid}, {"_id": 0, "id": 1})
                name = (res.get("name") or [{}])[0]
                full_name = name.get("text") or " ".join([" ".join(name.get("given", [])), name.get("family", "")]).strip()
                doc = {
                    "name": full_name or "Unknown",
                    "gender": (res.get("gender") or "Other").capitalize(),
                    "phone": next((t["value"] for t in res.get("telecom", []) if t.get("system") == "phone"), ""),
                    "uhid": uhid,
                    "status": "Active" if res.get("active", True) else "Discharged",
                    "department": "External Referral",
                    "insurance_provider": "External / Imported",
                    "blood_group": "Unknown",
                    "age": 0,
                    "allergies": "—",
                }
                if existing:
                    await db.patients.update_one({"id": existing["id"]}, {"$set": doc})
                    counts["Patient"] += 1
                    created_ids.append({"id": existing["id"], "uhid": uhid, "op": "update"})
                else:
                    import uuid as _uuid
                    doc["id"] = str(_uuid.uuid4())
                    doc["hospital_id"] = "h-meridian-bgl"
                    doc["created_at"] = datetime.now(timezone.utc).isoformat()
                    await db.patients.insert_one(doc)
                    counts["Patient"] += 1
                    created_ids.append({"id": doc["id"], "uhid": uhid, "op": "create"})
            elif rt == "Observation":
                ref = (res.get("subject") or {}).get("reference", "")
                if not ref.startswith("Patient/"):
                    counts["skipped"] += 1; continue
                target_id = ref.split("/", 1)[1]
                p = await db.patients.find_one({"id": target_id}, {"_id": 0, "id": 1, "uhid": 1, "hospital_id": 1})
                if not p:
                    counts["skipped"] += 1; continue
                comp = {c.get("code", {}).get("coding", [{}])[0].get("code"): c.get("valueQuantity", {}).get("value")
                        for c in res.get("component", [])}
                import uuid as _uuid
                rec = {
                    "id": str(_uuid.uuid4()),
                    "patient_id": p["id"], "patient_uhid": p["uhid"],
                    "hospital_id": p.get("hospital_id"),
                    "recorded_by": f"fhir:{key_rec['name']}",
                    "bp_sys": comp.get("8480-6") or 0, "bp_dia": comp.get("8462-4") or 0,
                    "hr": comp.get("8867-4") or 0, "temp": comp.get("8310-5") or 0,
                    "spo2": comp.get("59408-5") or 0, "rr": 16,
                    "notes": f"Imported via FHIR ({key_rec['name']})",
                    "ts": res.get("effectiveDateTime") or datetime.now(timezone.utc).isoformat(),
                    "source": "fhir",
                }
                await db.vitals.insert_one(rec)
                counts["Observation"] += 1
            elif rt == "MedicationRequest":
                ref = (res.get("subject") or {}).get("reference", "")
                if not ref.startswith("Patient/"):
                    counts["skipped"] += 1; continue
                target_id = ref.split("/", 1)[1]
                p = await db.patients.find_one({"id": target_id}, {"_id": 0, "id": 1, "uhid": 1, "hospital_id": 1})
                if not p:
                    counts["skipped"] += 1; continue
                drug_text = (res.get("medicationCodeableConcept") or {}).get("text", "Unknown")
                dose_inst = (res.get("dosageInstruction") or [{}])[0]
                rx_id = f"RX-{secrets.token_hex(3).upper()}"
                rec = {
                    "id": rx_id,
                    "patient_id": p["id"], "patient_uhid": p["uhid"],
                    "hospital_id": p.get("hospital_id"),
                    "drug": drug_text.split()[0] if drug_text else "Unknown",
                    "dose": " ".join(drug_text.split()[1:]) if " " in drug_text else "—",
                    "frequency": dose_inst.get("text", "1-0-1"),
                    "duration_days": 7,
                    "prescribed_by": (res.get("requester") or {}).get("display", "External Provider"),
                    "date": (res.get("authoredOn") or datetime.now(timezone.utc).isoformat())[:10],
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "source": "fhir",
                }
                await db.prescriptions.insert_one(rec)
                counts["MedicationRequest"] += 1
            else:
                counts["skipped"] += 1
        except Exception as e:
            counts["errors"] += 1
            logger.warning(f"FHIR inbound error on {rt}: {e}")

    await write_audit(f"api-key:{key_rec['id']}", "FHIR_INBOUND", target=bundle.get("id", "—"),
                      ip=get_client_ip(request), meta=counts)
    return {
        "resourceType": "Bundle", "type": "transaction-response",
        "imported": counts, "created": created_ids,
    }

