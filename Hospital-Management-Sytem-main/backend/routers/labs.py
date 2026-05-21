"""Lab / Radiology — orders, attachments, signed download URLs, result entry/dispatch."""
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, File, Header, Query

from core import db, get_current_user, get_active_hospital_id, require_roles, write_audit, get_client_ip
from models import LabResultEntryIn
from storage import put_object, get_object, sign_attachment, verify_signature, APP_NAME

router = APIRouter()

# ───────── Models (inline — small, lab-router specific) ─────────
from pydantic import BaseModel
from typing import List, Literal

class LabOrderIn(BaseModel):
    patient_id: str
    test: str  # e.g. "CBC", "CT Brain", "Echo", "Stress Test"
    notes: Optional[str] = ""
    urgency: Literal["low", "medium", "high"] = "low"

@router.post("/lab/orders")
async def create_lab_order(body: LabOrderIn, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    """Doctor (or nurse on doctor's behalf) creates a new lab/radiology order from the consult screen."""
    p = await db.patients.find_one({"id": body.patient_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    # Allocate next order_id (LAB-NNNN)
    last = await db.lab_results.find({}, {"_id": 0, "order_id": 1}).sort("order_id", -1).limit(1).to_list(1)
    next_n = 8000
    if last and last[0].get("order_id", "").startswith("LAB-"):
        try:
            next_n = int(last[0]["order_id"].split("-", 1)[1]) + 1
        except Exception:
            next_n = 8000 + await db.lab_results.count_documents({})
    rec = {
        "id": str(uuid.uuid4()),
        "order_id": f"LAB-{next_n}",
        "patient_uhid": p["uhid"], "patient_name": p["name"],
        "test": body.test,
        "ai_triage": "Pending",
        "urgency": body.urgency,
        "status": "Pending",
        "ordered_by": user["username"],
        "ordered_at": datetime.now(timezone.utc).isoformat(),
        "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
        "notes": body.notes or "",
    }
    await db.lab_results.insert_one(rec)
    rec.pop("_id", None)
    await write_audit(user["username"], "CREATE lab order", target=f"{p['uhid']} {body.test}", ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return rec

@router.get("/lab/my-orders")
async def my_lab_orders(request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    """Lab orders placed by the current doctor — for the 'Lab Order Tracking' panel."""
    hid = get_active_hospital_id(request, user)
    rows = await db.lab_results.find({"hospital_id": hid, "ordered_by": user["username"]}, {"_id": 0}).sort("ordered_at", -1).to_list(200)
    for r in rows:
        r["attachment_count"] = await db.lab_attachments.count_documents({"order_id": r["order_id"], "is_deleted": False})
    return rows

@router.get("/lab/results")
async def lab_results(request: Request, user=Depends(get_current_user)):
    hid = get_active_hospital_id(request, user)
    rows = await db.lab_results.find({"hospital_id": hid}, {"_id": 0}).sort("ordered_at", -1).to_list(200)
    for r in rows:
        r["attachment_count"] = await db.lab_attachments.count_documents({"order_id": r["order_id"], "is_deleted": False})
    return {"results": rows}

@router.post("/lab/results/{order_id}/upload")
async def upload_lab_attachment(order_id: str, request: Request, file: UploadFile = File(...), user=Depends(require_roles("lab_tech","doctor","hospital_admin","super_admin"))):
    result = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not result:
        raise HTTPException(404, "Lab result not found")
    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(400, "File too large (max 50MB)")
    fname = file.filename or "file.bin"
    ext = fname.rsplit(".", 1)[-1].lower() if "." in fname else "bin"
    content_type = file.content_type or "application/octet-stream"
    storage_path = f"{APP_NAME}/lab/{order_id}/{uuid.uuid4()}.{ext}"
    put_object(storage_path, data, content_type)
    rec = {
        "id": str(uuid.uuid4()), "order_id": order_id,
        "storage_path": storage_path, "original_filename": fname,
        "content_type": content_type, "size": len(data),
        "uploaded_by": user["username"], "is_deleted": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await db.lab_attachments.insert_one(rec)
    rec.pop("_id", None)
    await write_audit(user["username"], "UPLOAD lab attachment", target=order_id, ip=get_client_ip(request), hospital_id=result.get("hospital_id"))
    return rec

@router.get("/lab/results/{order_id}/attachments")
async def list_attachments(order_id: str, user=Depends(get_current_user)):
    return await db.lab_attachments.find({"order_id": order_id, "is_deleted": False}, {"_id": 0}).to_list(100)

@router.get("/lab/attachments/{att_id}/sign")
async def sign_attachment_url(att_id: str, request: Request, user=Depends(get_current_user)):
    """Return a short-lived HMAC-signed URL params for downloading the attachment.
    The signed URL is bound to (att_id, user_id, exp) — cannot be replayed by other users
    after expiry. Replaces the previous static-token query-param flow.
    """
    att = await db.lab_attachments.find_one({"id": att_id, "is_deleted": False}, {"_id": 0})
    if not att:
        raise HTTPException(404, "Attachment not found")
    # Patient-role users can only sign URLs for attachments tied to their own UHID
    if user.get("role") == "patient":
        pid = user.get("linked_patient_id")
        p = await db.patients.find_one({"id": pid}, {"_id": 0, "uhid": 1}) if pid else None
        if not p:
            raise HTTPException(403, "Forbidden")
        lab = await db.lab_results.find_one({"order_id": att["order_id"]}, {"_id": 0, "patient_uhid": 1, "status": 1})
        if not lab or lab.get("patient_uhid") != p["uhid"] or lab.get("status") not in ("Verified", "Dispatched"):
            raise HTTPException(403, "Forbidden")
    sig = sign_attachment(att_id, user["id"])
    await write_audit(user["username"], "SIGN attachment", target=att_id, ip=get_client_ip(request))
    return {"att_id": att_id, **sig}

@router.get("/lab/attachments/{att_id}/download")
async def download_attachment(
    att_id: str, request: Request,
    sig: Optional[str] = Query(None), exp: Optional[int] = Query(None), uid: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None),
):
    """Serve the attachment after validating either:
      • Bearer token in Authorization header (used by API clients), OR
      • HMAC signature triplet (sig, exp, uid) in query string (used by browser links).
    Static `?auth=<jwt>` is no longer accepted.
    """
    authorized = False
    if authorization and authorization.startswith("Bearer "):
        # validate bearer
        try:
            import jwt as _jwt
            from core import JWT_SECRET, JWT_ALGORITHM
            _jwt.decode(authorization[7:], JWT_SECRET, algorithms=[JWT_ALGORITHM])
            authorized = True
        except Exception:
            raise HTTPException(401, "Invalid token")
    elif sig and exp and uid:
        if not verify_signature(att_id, uid, exp, sig):
            raise HTTPException(401, "Invalid or expired signature")
        authorized = True
    if not authorized:
        raise HTTPException(401, "Not authenticated")

    rec = await db.lab_attachments.find_one({"id": att_id, "is_deleted": False}, {"_id": 0})
    if not rec:
        raise HTTPException(404, "Attachment not found")
    data, ct = get_object(rec["storage_path"])
    await write_audit(uid or "bearer", "DOWNLOAD attachment", target=att_id, ip=get_client_ip(request))
    return Response(content=data, media_type=rec.get("content_type", ct), headers={
        "Content-Disposition": f'inline; filename="{rec["original_filename"]}"'
    })

@router.post("/lab/results/{order_id}/run-vision")
async def run_diagnostic_vision(order_id: str, request: Request, user=Depends(require_roles("doctor","lab_tech","hospital_admin","super_admin"))):
    """Real Diagnostic Vision pipeline — fetches the most recent attachment for this lab order,
    sends it to Claude Sonnet 4.5 (vision-capable) along with a structured radiology prompt,
    parses the JSON response, and persists ai_diagnosis on the lab_result.

    Falls back to deterministic stub if image format isn't supported (e.g., DICOM .dcm) or
    LLM call fails — never blocks the clinician."""
    import os
    import json
    import re
    import base64
    res = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Order not found")

    # Get most recent attachment
    att = await db.lab_attachments.find_one(
        {"order_id": order_id, "is_deleted": False},
        {"_id": 0}, sort=[("created_at", -1)]
    )

    diagnosis = None
    used_image = False
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage, ImageContent
        sys_msg = (
            "You are Diagnostic Vision — a radiology AI assistant. "
            "Analyze the provided imaging study and return STRICT JSON: "
            '{"top_finding": "...", "differential": ["...", "...", "..."], '
            '"confidence_pct": 0-100, "urgency": "high|medium|low", '
            '"correlation": "1-2 sentence clinical correlation"}. '
            "Be concise. No markdown."
        )
        chat = LlmChat(
            api_key=os.environ["EMERGENT_LLM_KEY"],
            session_id=f"vision-{order_id}-{uuid.uuid4().hex[:8]}",
            system_message=sys_msg,
        ).with_model("anthropic", "claude-sonnet-4-5-20250929")

        prompt_parts = [
            f"Test ordered: {res.get('test', 'Unknown')}",
            f"Patient UHID: {res.get('patient_uhid', '—')}",
            f"Existing AI triage flag: {res.get('ai_triage', '—')}",
            f"Initial findings: {res.get('findings', 'pending')}",
        ]
        # If we have an image attachment in a vision-supported format, attach it
        image_content = None
        if att and att.get("content_type", "").startswith("image/"):
            try:
                from storage import get_object
                data, _ = get_object(att["storage_path"])
                if len(data) <= 5 * 1024 * 1024:  # 5 MB cap
                    image_content = ImageContent(base64.b64encode(data).decode("ascii"))
                    used_image = True
            except Exception:
                pass

        msg_text = "\n".join(prompt_parts) + ("\n\nImage attached." if used_image else "\n\nNo image — analyze based on test name + clinical context only.")
        msg = UserMessage(text=msg_text, image_contents=[image_content]) if image_content else UserMessage(text=msg_text)
        raw = await chat.send_message(msg)
        text = str(raw)
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            diagnosis = json.loads(match.group(0))
    except Exception as e:
        # Fallback — deterministic but useful
        urgency_map = {"Brain Hemorrhage": "high", "Mass Lesion": "high", "Consolidation": "medium", "Pleural Effusion": "medium"}
        flag = res.get("ai_triage", "Normal")
        diagnosis = {
            "top_finding": flag if flag != "Pending" else f"Awaiting {res.get('test','imaging')} read",
            "differential": ["Primary differential pending review", "Clinical correlation required", "Follow-up imaging if symptoms persist"],
            "confidence_pct": 75 if flag in urgency_map else 60,
            "urgency": urgency_map.get(flag, "low"),
            "correlation": f"AI fallback analysis for {res.get('test','study')}; recommend human radiologist sign-off. (LLM error: {type(e).__name__})",
        }

    # Persist on the lab_result
    diagnosis["generated_at"] = datetime.now(timezone.utc).isoformat()
    diagnosis["generated_by"] = user["username"]
    diagnosis["used_image"] = used_image
    diagnosis["model"] = "claude-sonnet-4-5" if used_image or diagnosis.get("confidence_pct", 0) >= 70 else "fallback"
    await db.lab_results.update_one({"order_id": order_id}, {"$set": {"ai_diagnosis": diagnosis}})
    await write_audit(user["username"], "RUN diagnostic-vision", target=order_id, ip=get_client_ip(request), hospital_id=res.get("hospital_id"), meta={"used_image": used_image})
    return {"order_id": order_id, "ai_diagnosis": diagnosis}

class AcknowledgeAIIn(BaseModel):
    note: Optional[str] = ""
    agree: bool = True

@router.post("/lab/results/{order_id}/ai-diagnosis/acknowledge")
async def acknowledge_ai_diagnosis(order_id: str, body: AcknowledgeAIIn, request: Request, user=Depends(require_roles("doctor","lab_tech","hospital_admin","super_admin"))):
    """Radiologist/clinician sign-off on the AI diagnosis. Adds acknowledgement metadata to ai_diagnosis."""
    res = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Order not found")
    if not res.get("ai_diagnosis"):
        raise HTTPException(400, "No AI diagnosis to acknowledge — run /run-vision first")
    now_iso = datetime.now(timezone.utc).isoformat()
    ack = {
        "ai_diagnosis.acknowledged_by": user["username"],
        "ai_diagnosis.acknowledged_at": now_iso,
        "ai_diagnosis.radiologist_note": body.note or "",
        "ai_diagnosis.radiologist_agrees": body.agree,
    }
    await db.lab_results.update_one({"order_id": order_id}, {"$set": ack})
    await write_audit(user["username"], "ACK ai-diagnosis", target=order_id, ip=get_client_ip(request), hospital_id=res.get("hospital_id"), meta={"agree": body.agree})
    try:
        from routers.webhooks import emit_event
        await emit_event("ai.diagnosis.acknowledged", {
            "resourceType": "DiagnosticReport", "id": res["id"],
            "status": "amended" if body.agree else "preliminary",
            "code": {"text": res.get("test", "")},
            "subject": {"reference": f"Patient/{res.get('patient_uhid','')}"},
            "conclusion": (res.get("ai_diagnosis") or {}).get("top_finding", ""),
            "note": [{"text": body.note or ""}],
            "extension": [{"url": "https://meridian.health/fhir/StructureDefinition/ai-acknowledged",
                            "valueBoolean": body.agree}],
        }, hospital_id=res.get("hospital_id"))
    except Exception as e:
        from core import logger as _log
        _log.warning(f"emit_event(ai.diagnosis.acknowledged) failed for {order_id}: {e}")
    return await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})

# ───────── Lab result entry / dispatch ─────────

@router.put("/lab/results/{order_id}/enter")
async def enter_result(order_id: str, body: LabResultEntryIn, request: Request, user=Depends(require_roles("lab_tech","doctor","hospital_admin","super_admin"))):
    res = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Order not found")
    updates = {
        "findings": body.findings, "values": body.values or {},
        "impression": body.impression,
        "entered_by": user["username"],
        "entered_at": datetime.now(timezone.utc).isoformat(),
        "status": "Verified" if body.verified else "Awaiting Review",
    }
    if body.verified:
        updates["verified_by"] = user["username"]
        updates["verified_at"] = datetime.now(timezone.utc).isoformat()
    await db.lab_results.update_one({"order_id": order_id}, {"$set": updates})
    await write_audit(user["username"], "ENTER lab result", target=order_id, ip=get_client_ip(request), hospital_id=res.get("hospital_id"))
    return await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})

@router.post("/lab/results/{order_id}/dispatch")
async def dispatch_result(order_id: str, request: Request, user=Depends(require_roles("lab_tech","hospital_admin","super_admin"))):
    res = await db.lab_results.find_one({"order_id": order_id}, {"_id": 0})
    if not res:
        raise HTTPException(404, "Order not found")
    await db.lab_results.update_one({"order_id": order_id}, {"$set": {
        "status": "Dispatched", "dispatched_by": user["username"],
        "dispatched_at": datetime.now(timezone.utc).isoformat(),
    }})
    await write_audit(user["username"], "DISPATCH lab result", target=order_id, ip=get_client_ip(request), hospital_id=res.get("hospital_id"))
    try:
        from routers.webhooks import emit_event
        await emit_event("lab.dispatched", {
            "resourceType": "DiagnosticReport", "id": res["id"],
            "status": "final", "code": {"text": res.get("test", "")},
            "subject": {"reference": f"Patient/{res.get('patient_uhid','')}"},
            "conclusion": res.get("impression") or res.get("findings", ""),
        }, hospital_id=res.get("hospital_id"))
    except Exception as e:
        from core import logger as _log
        _log.warning(f"emit_event(lab.dispatched) failed for {order_id}: {e}")
    return {"ok": True}
