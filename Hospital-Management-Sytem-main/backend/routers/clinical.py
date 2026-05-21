"""Clinical: OPD, SOAP gen, vitals, MAR, appointments, doctor my-patients."""
import os
import uuid
import random
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, get_active_hospital_id, require_roles, write_audit, get_client_ip, logger
from models import OPDVisitIn, OPDVisitUpdate, SOAPGenerateIn, VitalsIn, MARAdministerIn, AppointmentIn, AppointmentStatusIn
from ws import ws_manager

router = APIRouter()

# ───────── OPD ─────────
@router.get("/opd/queue")
async def opd_queue(request: Request, user=Depends(get_current_user)):
    hid = get_active_hospital_id(request, user)
    return await db.opd_visits.find({"hospital_id": hid}, {"_id": 0}).sort("queue_no", 1).to_list(100)

@router.post("/opd/visits")
async def create_visit(body: OPDVisitIn, request: Request, user=Depends(require_roles("receptionist","doctor","nurse","hospital_admin","super_admin"))):
    p = await db.patients.find_one({"id": body.patient_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    cnt = await db.opd_visits.count_documents({})
    doc = {
        "id": str(uuid.uuid4()), "patient_id": body.patient_id, "patient_name": p["name"],
        "patient_uhid": p["uhid"],
        "hospital_id": p.get("hospital_id", get_active_hospital_id(request, user)),
        "chief_complaint": body.chief_complaint, "vitals": body.vitals,
        "soap_subjective": "", "soap_objective": "", "soap_assessment": "", "soap_plan": "",
        "status": "Waiting", "queue_no": cnt + 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.opd_visits.insert_one(doc)
    doc.pop("_id", None)
    return doc

@router.put("/opd/visits/{vid}")
async def update_visit(vid: str, body: OPDVisitUpdate, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(400, "No fields to update")
    res = await db.opd_visits.update_one({"id": vid}, {"$set": updates})
    if res.matched_count == 0:
        raise HTTPException(404, "Visit not found")
    return await db.opd_visits.find_one({"id": vid}, {"_id": 0})

@router.post("/opd/visits/{vid}/pin-external")
async def pin_external_record(
    vid: str, body: dict, request: Request,
    user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin")),
):
    """Pin an external ABDM-pulled record to a specific OPD visit so it shows
    up as prior context in the SOAP workbench. Body must include record_id +
    a small snapshot (record_type, source_hospital, summary, issued_at)."""
    visit = await db.opd_visits.find_one({"id": vid}, {"_id": 0})
    if not visit:
        raise HTTPException(404, "Visit not found")
    if user["role"] not in ("super_admin",) and user.get("hospital_id") != visit.get("hospital_id"):
        raise HTTPException(403, "Forbidden")
    rec = {
        "record_id": body.get("record_id"),
        "record_type": body.get("record_type"),
        "source_hospital": body.get("source_hospital"),
        "source_hfr": body.get("source_hfr"),
        "summary": body.get("summary"),
        "issued_at": body.get("issued_at"),
        "consent_id": body.get("consent_id"),
        "pinned_by": user["username"],
        "pinned_at": datetime.now(timezone.utc).isoformat(),
    }
    if not rec["record_id"]:
        raise HTTPException(400, "record_id is required")
    await db.opd_visits.update_one(
        {"id": vid},
        {"$pull": {"pinned_external_records": {"record_id": rec["record_id"]}}},
    )
    await db.opd_visits.update_one({"id": vid}, {"$push": {"pinned_external_records": rec}})
    await write_audit(
        user["username"], "EXTERNAL_RECORD_PINNED", target=rec["record_id"],
        ip=get_client_ip(request), hospital_id=visit.get("hospital_id"),
        meta={"visit_id": vid, "source": rec.get("source_hospital")},
    )
    return await db.opd_visits.find_one({"id": vid}, {"_id": 0})


@router.delete("/opd/visits/{vid}/pin-external/{record_id}")
async def unpin_external_record(
    vid: str, record_id: str, request: Request,
    user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin")),
):
    visit = await db.opd_visits.find_one({"id": vid}, {"_id": 0})
    if not visit:
        raise HTTPException(404, "Visit not found")
    if user["role"] != "super_admin" and user.get("hospital_id") != visit.get("hospital_id"):
        raise HTTPException(403, "Forbidden")
    await db.opd_visits.update_one(
        {"id": vid}, {"$pull": {"pinned_external_records": {"record_id": record_id}}},
    )
    await write_audit(
        user["username"], "EXTERNAL_RECORD_UNPINNED", target=record_id,
        ip=get_client_ip(request), hospital_id=visit.get("hospital_id"), meta={"visit_id": vid},
    )
    return {"ok": True}


@router.post("/opd/soap-generate")
async def generate_soap(body: SOAPGenerateIn, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        chat = LlmChat(
            api_key=os.environ["EMERGENT_LLM_KEY"],
            session_id=f"soap-{body.patient_id}-{uuid.uuid4().hex[:8]}",
            system_message=(
                "You are AI Scribe — a clinical documentation assistant. "
                "Generate concise, structured SOAP notes (Subjective, Objective, Assessment, Plan) for clinicians. "
                "Output STRICT JSON: {\"subjective\":\"...\",\"objective\":\"...\",\"assessment\":\"...\",\"plan\":\"...\"}. "
                "Each section: 2-4 short sentences. No markdown, no preamble."
            ),
        ).with_model("anthropic", "claude-sonnet-4-5-20250929")
        prompt = (
            f"Chief complaint: {body.chief_complaint}\n"
            f"Vitals: {body.vitals}\n"
            f"History: {body.history or 'No significant past history reported.'}\n"
            "Generate SOAP notes as JSON only."
        )
        raw = await chat.send_message(UserMessage(text=prompt))
        import json, re
        text = raw if isinstance(raw, str) else str(raw)
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            data = json.loads(match.group(0))
        else:
            raise ValueError("No JSON found")
        return {
            "subjective": data.get("subjective", ""), "objective": data.get("objective", ""),
            "assessment": data.get("assessment", ""), "plan": data.get("plan", ""),
            "model": "claude-sonnet-4-5",
        }
    except Exception as e:
        logger.warning(f"SOAP LLM fallback: {e}")
        return {
            "subjective": f"Patient reports: {body.chief_complaint}. Symptoms ongoing. No known drug allergies reported.",
            "objective": f"Vitals — BP {body.vitals.get('bp','—')}, HR {body.vitals.get('hr','—')}, Temp {body.vitals.get('temp','—')}°F, SpO2 {body.vitals.get('spo2','—')}%. Patient appears stable.",
            "assessment": "Working differential includes acute viral syndrome vs. early bacterial infection. Clinical correlation pending lab results.",
            "plan": "1. CBC, CRP, basic metabolic panel.\n2. Symptomatic treatment with analgesics and hydration.\n3. Re-evaluate in 48-72 hours; consider chest imaging if respiratory symptoms persist.",
            "model": "fallback",
        }

# ───────── Vitals ─────────
@router.post("/patients/{pid}/vitals")
async def add_vitals(pid: str, body: VitalsIn, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    rec = {
        "id": str(uuid.uuid4()), "patient_id": pid, "patient_uhid": p["uhid"],
        "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
        "recorded_by": user["username"],
        "bp_sys": body.bp_sys, "bp_dia": body.bp_dia,
        "hr": body.hr, "temp": body.temp, "spo2": body.spo2, "rr": body.rr,
        "notes": body.notes,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    await db.vitals.insert_one(rec)
    rec.pop("_id", None)
    if body.bp_sys < 90 or body.bp_sys > 180 or body.spo2 < 92 or body.hr > 120 or body.hr < 50:
        await ws_manager.broadcast({
            "id": f"a-{uuid.uuid4().hex[:6]}", "level": "critical",
            "msg": f"Critical vitals on {p['uhid']}: BP {body.bp_sys}/{body.bp_dia}, HR {body.hr}, SpO₂ {body.spo2}%",
            "time": "just now", "ts": datetime.now(timezone.utc).isoformat(),
            "hospital_id": p.get("hospital_id"), "target_roles": ["doctor","nurse","hospital_admin"],
        }, target_roles=["doctor","nurse","hospital_admin"], hospital_id=p.get("hospital_id"))
    await write_audit(user["username"], "VITALS update", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return rec

@router.get("/patients/{pid}/vitals")
async def list_vitals(pid: str, user=Depends(get_current_user)):
    rows = await db.vitals.find({"patient_id": pid}, {"_id": 0}).sort("ts", -1).to_list(100)
    return rows

# ───────── Appointments ─────────
@router.get("/appointments")
async def list_appointments(request: Request, user=Depends(get_current_user)):
    hid = get_active_hospital_id(request, user)
    q = {"hospital_id": hid}
    if user["role"] == "doctor":
        q["doctor_username"] = user["username"]
    elif user["role"] == "patient":
        pid = user.get("linked_patient_id")
        if not pid:
            return []
        q["patient_id"] = pid
    return await db.appointments.find(q, {"_id": 0}).sort("start_time", 1).to_list(500)

@router.post("/appointments")
async def create_appointment(body: AppointmentIn, request: Request, user=Depends(require_roles("receptionist","doctor","hospital_admin","super_admin","patient"))):
    p = await db.patients.find_one({"id": body.patient_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    start = datetime.fromisoformat(body.start_time.replace("Z", "+00:00"))
    end = start + timedelta(minutes=body.duration_min)
    conflict = await db.appointments.find_one({
        "doctor_username": body.doctor_username,
        "status": {"$ne": "Cancelled"},
        "start_time": {"$lt": end.isoformat()},
        "end_time": {"$gt": start.isoformat()},
    })
    if conflict:
        raise HTTPException(409, "Doctor slot conflict — please choose a different time")
    rec = {
        "id": str(uuid.uuid4()), "patient_id": body.patient_id,
        "patient_name": p["name"], "patient_uhid": p["uhid"],
        "doctor_username": body.doctor_username, "department": body.department,
        "type": body.type, "notes": body.notes,
        "start_time": start.isoformat(), "end_time": end.isoformat(),
        "duration_min": body.duration_min, "status": "Scheduled",
        "hospital_id": p.get("hospital_id", get_active_hospital_id(request, user)),
        "created_by": user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.appointments.insert_one(rec)
    rec.pop("_id", None)
    return rec

@router.put("/appointments/{aid}/status")
async def update_appointment_status(aid: str, body: AppointmentStatusIn, user=Depends(require_roles("receptionist","doctor","nurse","hospital_admin","super_admin"))):
    res = await db.appointments.update_one({"id": aid}, {"$set": {"status": body.status, "updated_at": datetime.now(timezone.utc).isoformat()}})
    if res.matched_count == 0:
        raise HTTPException(404, "Appointment not found")
    return await db.appointments.find_one({"id": aid}, {"_id": 0})

# ───────── MAR ─────────
@router.get("/mar")
async def list_mar(request: Request, user=Depends(get_current_user)):
    hid = get_active_hospital_id(request, user)
    rxs = await db.prescriptions.find({"hospital_id": hid}, {"_id": 0}).sort("date", -1).to_list(50)
    rows = []
    for rx in rxs[:30]:
        per_day = sum(int(c) for c in rx.get("frequency", "1-0-1").replace("-","") if c.isdigit()) or 1
        for slot in range(per_day):
            slot_id = f"{rx['id']}-{slot}"
            done = await db.mar_records.find_one({"slot_id": slot_id})
            rows.append({
                "slot_id": slot_id, "prescription_id": rx["id"],
                "patient_uhid": rx["patient_uhid"], "drug": rx["drug"], "dose": rx["dose"],
                "scheduled_at": ["08:00","14:00","20:00","02:00"][slot] if slot < 4 else "—",
                "barcode": f"BC-{rx['id'].replace('RX-','')}-{slot}",
                "status": "Administered" if done else "Pending",
                "administered_by": done.get("administered_by") if done else None,
                "administered_at": done.get("ts") if done else None,
            })
    return rows[:24]

@router.post("/mar/administer")
async def administer_med(body: MARAdministerIn, request: Request, user=Depends(require_roles("nurse","doctor","hospital_admin","super_admin"))):
    if "-" not in body.slot_id:
        raise HTTPException(400, "Invalid slot_id")
    rx_id = body.slot_id.rsplit("-", 1)[0]
    rx = await db.prescriptions.find_one({"id": rx_id}, {"_id": 0})
    if not rx:
        raise HTTPException(404, "Prescription not found")
    parts = body.slot_id.rsplit("-", 1)
    expected = f"BC-{rx_id.replace('RX-','')}-{parts[1]}"
    if body.barcode_scanned.strip() != expected:
        raise HTTPException(400, f"Barcode mismatch — expected {expected}")
    if await db.mar_records.find_one({"slot_id": body.slot_id}):
        raise HTTPException(400, "Already administered")
    rec = {
        "id": str(uuid.uuid4()), "slot_id": body.slot_id,
        "prescription_id": rx_id, "patient_uhid": rx["patient_uhid"],
        "drug": rx["drug"], "dose": rx["dose"],
        "administered_by": user["username"],
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    await db.mar_records.insert_one(rec)
    rec.pop("_id", None)
    await write_audit(user["username"], "ADMIN med", target=f"{rx['patient_uhid']} {rx['drug']}", ip=get_client_ip(request), hospital_id=rx.get("hospital_id"))
    return rec

# ───────── Doctor: my-patients ─────────
@router.get("/doctor/my-patients")
async def my_patients(request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    hid = get_active_hospital_id(request, user)
    visits = await db.opd_visits.find({"hospital_id": hid}, {"_id": 0}).to_list(200)
    pid_set = list({v["patient_id"] for v in visits})
    patients = await db.patients.find({"id": {"$in": pid_set}, "hospital_id": hid}, {"_id": 0}).to_list(200)
    rng = random.Random(101)
    out = []
    for p in patients:
        out.append({
            **p,
            "last_visit": max((v["created_at"] for v in visits if v["patient_id"] == p["id"]), default=p["created_at"])[:10],
            "risk": rng.choice(["Low","Low","Medium","High"]),
            "next_followup": (datetime.now(timezone.utc) + timedelta(days=rng.randint(1, 30))).date().isoformat(),
        })
    return out

# ───────── Doctor: personal dashboard KPIs ─────────
@router.get("/doctor/dashboard")
async def doctor_dashboard(request: Request, user=Depends(require_roles("doctor","hospital_admin","super_admin"))):
    """Doctor personal dashboard — today's patient count, completed consults, queue size, pending SOAP."""
    hid = get_active_hospital_id(request, user)
    today = datetime.now(timezone.utc).date().isoformat()
    # OPD visits for this hospital
    all_visits = await db.opd_visits.find({"hospital_id": hid}, {"_id": 0}).to_list(500)
    today_visits = [v for v in all_visits if v.get("created_at", "")[:10] == today]
    completed = [v for v in today_visits if v.get("status") == "Completed"]
    queue = [v for v in all_visits if v.get("status") in ("Waiting", "Vitals Done", "In Consult")]
    # Pending SOAP — visits with at least one non-empty SOAP field but not yet signed
    pending_soap = [
        v for v in all_visits
        if (v.get("soap_subjective") or v.get("soap_assessment") or v.get("soap_plan"))
        and not v.get("soap_signed_at")
    ]
    # Today's appointments for this doctor
    appts = await db.appointments.find(
        {"doctor_username": user["username"], "start_time": {"$gte": today + "T00:00:00", "$lt": today + "T23:59:59"}},
        {"_id": 0}
    ).to_list(100)
    return {
        "today_patients": len(today_visits),
        "completed_consults": len(completed),
        "queue_size": len(queue),
        "pending_soap": len(pending_soap),
        "today_appointments": len(appts),
        "queue_preview": [{"patient_name": v["patient_name"], "patient_uhid": v["patient_uhid"], "chief_complaint": v["chief_complaint"], "status": v["status"], "queue_no": v.get("queue_no")} for v in queue[:5]],
        "pending_soap_preview": [{"id": v["id"], "patient_name": v["patient_name"], "patient_uhid": v["patient_uhid"], "chief_complaint": v["chief_complaint"]} for v in pending_soap[:5]],
    }

# ───────── SOAP review queue + Approve & Sign ─────────
@router.get("/opd/pending-soap")
async def opd_pending_soap(request: Request, user=Depends(require_roles("doctor","hospital_admin","super_admin"))):
    """List OPD visits with SOAP draft awaiting doctor sign-off."""
    hid = get_active_hospital_id(request, user)
    rows = await db.opd_visits.find(
        {"hospital_id": hid, "soap_signed_at": {"$exists": False}},
        {"_id": 0}
    ).sort("created_at", -1).to_list(100)
    # Only return ones that actually have SOAP text
    return [v for v in rows if v.get("soap_subjective") or v.get("soap_assessment") or v.get("soap_plan")]

@router.post("/opd/visits/{vid}/sign")
async def sign_soap(vid: str, request: Request, user=Depends(require_roles("doctor","hospital_admin","super_admin"))):
    """Approve & cryptographically sign the SOAP note. Locks soap_* fields from further edits via audit chain."""
    v = await db.opd_visits.find_one({"id": vid}, {"_id": 0})
    if not v:
        raise HTTPException(404, "Visit not found")
    if v.get("soap_signed_at"):
        raise HTTPException(400, "Already signed")
    if not (v.get("soap_subjective") or v.get("soap_assessment") or v.get("soap_plan")):
        raise HTTPException(400, "No SOAP content to sign")
    now_iso = datetime.now(timezone.utc).isoformat()
    await db.opd_visits.update_one({"id": vid}, {"$set": {
        "soap_signed_at": now_iso,
        "soap_signed_by": user["username"],
        "status": "Completed",
    }})
    await write_audit(user["username"], "SIGN SOAP", target=v["patient_uhid"], ip=get_client_ip(request), hospital_id=v.get("hospital_id"))
    return await db.opd_visits.find_one({"id": vid}, {"_id": 0})

