"""AI-powered Medication Reconciliation — diffs the patient's current in-hospital
prescriptions against records pulled from other ABDM-participating hospitals
to flag duplicates, drug-drug interactions, dose conflicts, and likely-stopped meds.

Powered by GPT-5.2 via the Emergent LLM key. Falls back to a deterministic
rule-based diff if the LLM call fails or returns malformed JSON.
"""
import os
import re
import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, require_roles, write_audit, get_client_ip, logger

router = APIRouter()


def _norm_drug(name: str | None) -> str:
    """Lowercase, strip dosage / brand tokens, keep first word — for naive duplicate detection."""
    if not name:
        return ""
    base = re.sub(r"\b\d+\s?(mg|mcg|ml|g|iu|%)\b", "", name, flags=re.I)
    base = re.sub(r"[^a-z0-9 ]+", " ", base.lower()).strip()
    return base.split()[0] if base else ""


def _rule_based_fallback(current_rx: list[dict], external_rx: list[dict]) -> dict:
    """Deterministic diff when LLM is unavailable. Returns the same schema."""
    cur_norm = [(r, _norm_drug(r.get("drug"))) for r in current_rx]
    ext_norm = [(r, _norm_drug(r.get("drug") or r.get("summary"))) for r in external_rx]

    duplicates = []
    seen = set()
    for cr, c in cur_norm:
        if not c:
            continue
        for er, e in ext_norm:
            if c == e and (cr.get("id"), er.get("record_id")) not in seen:
                seen.add((cr.get("id"), er.get("record_id")))
                duplicates.append({
                    "drug": cr.get("drug"),
                    "current_rx_id": cr.get("id"),
                    "external_record_id": er.get("record_id"),
                    "external_source": er.get("source_hospital"),
                    "reason": "Same drug name detected in both records",
                    "severity": "moderate",
                })

    cur_names = {c for _, c in cur_norm if c}
    ext_names_with_meta = [(er, e) for er, e in ext_norm if e]
    stopped_meds = []
    for er, e in ext_names_with_meta:
        if e and e not in cur_names:
            stopped_meds.append({
                "drug_hint": er.get("summary") or er.get("drug") or e,
                "external_record_id": er.get("record_id"),
                "external_source": er.get("source_hospital"),
                "issued_at": er.get("issued_at"),
                "note": "Present in external history but not in current Rx — verify if intentionally discontinued.",
            })

    return {
        "summary": (
            f"Heuristic diff: {len(current_rx)} current Rx vs {len(external_rx)} external Rx · "
            f"{len(duplicates)} possible duplicate(s), {len(stopped_meds)} med(s) only in external history."
        ),
        "duplicates": duplicates[:10],
        "interactions": [],
        "stopped_meds": stopped_meds[:10],
        "recommendations": [
            "Manually review duplicates above and consolidate orders if redundant.",
            "Confirm with patient whether the externally-prescribed medications were intentionally discontinued.",
        ],
        "model": "fallback",
    }


@router.post("/patients/{pid}/medication-reconciliation")
async def reconcile_medications(
    pid: str, request: Request,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if user["role"] != "super_admin" and user.get("hospital_id") != p["hospital_id"]:
        raise HTTPException(403, "Forbidden")

    # Gather current in-hospital prescriptions
    current_rx = await db.prescriptions.find(
        {"patient_id": pid}, {"_id": 0},
    ).sort("date", -1).limit(50).to_list(50)

    # Gather external Prescription records via non-revoked inbound consents
    cursor = db.abdm_consents.find(
        {
            "hospital_id": p["hospital_id"],
            "patient_uhid": p["uhid"],
            "direction": "inbound",
            "status": {"$ne": "REVOKED"},
        },
        {"_id": 0, "id": 1, "fetched_records": 1, "created_at": 1},
    ).sort("created_at", -1)
    consents = await cursor.to_list(50)
    external_rx: list[dict] = []
    for c in consents:
        for r in (c.get("fetched_records") or []):
            if r.get("record_type") == "Prescription":
                external_rx.append({**r, "consent_id": c["id"]})

    if not current_rx and not external_rx:
        return {
            "patient_uhid": p["uhid"],
            "current_count": 0,
            "external_count": 0,
            "summary": "No medications on file (in-hospital or external).",
            "duplicates": [], "interactions": [], "stopped_meds": [], "recommendations": [],
            "model": "noop",
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    # AI reconciliation via Claude Sonnet 4.5
    result: dict | None = None
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage

        # Compact payloads to keep token budget tight
        cur_payload = [
            {"id": r.get("id"), "drug": r.get("drug"), "dose": r.get("dose"),
             "frequency": r.get("frequency"), "duration": r.get("duration"),
             "prescribed_by": r.get("prescribed_by"), "date": r.get("date")}
            for r in current_rx
        ]
        ext_payload = [
            {"record_id": r.get("record_id"), "source": r.get("source_hospital"),
             "summary": r.get("summary"), "drug": r.get("drug"),
             "issued_at": r.get("issued_at")}
            for r in external_rx
        ]

        chat = LlmChat(
            api_key=os.environ["EMERGENT_LLM_KEY"],
            session_id=f"medrecon-{pid}-{uuid.uuid4().hex[:8]}",
            system_message=(
                "You are an AI Medication Reconciliation assistant for clinicians in India. "
                "You compare a patient's current in-hospital prescriptions against records pulled "
                "from other ABDM-participating hospitals. "
                "Output STRICT JSON with this schema: {"
                "\"summary\": \"1-2 sentence overview\","
                "\"duplicates\": [{\"drug\":\"...\",\"current_rx_id\":\"...\",\"external_record_id\":\"...\","
                "\"external_source\":\"...\",\"reason\":\"...\",\"severity\":\"low|moderate|high\"}],"
                "\"interactions\": [{\"drug_a\":\"...\",\"drug_b\":\"...\",\"mechanism\":\"...\","
                "\"severity\":\"low|moderate|high\",\"recommendation\":\"...\"}],"
                "\"stopped_meds\": [{\"drug_hint\":\"...\",\"external_record_id\":\"...\","
                "\"external_source\":\"...\",\"issued_at\":\"...\",\"note\":\"...\"}],"
                "\"recommendations\": [\"actionable bullet\", \"...\"]}. "
                "Severity rules: high = life-threatening / contraindicated; moderate = clinically significant; "
                "low = monitor. No markdown, no preamble, output JSON only."
            ),
        ).with_model("openai", "gpt-5.2")

        prompt = (
            f"Patient: {p.get('name')} · age {p.get('age')} · {p.get('gender')} · "
            f"allergies: {p.get('allergies') or 'NKDA'}\n\n"
            f"CURRENT in-hospital prescriptions ({len(cur_payload)}):\n{json.dumps(cur_payload)}\n\n"
            f"EXTERNAL prescription history via ABDM ({len(ext_payload)}):\n{json.dumps(ext_payload)}\n\n"
            "Reconcile these. Return JSON only."
        )
        raw = await chat.send_message(UserMessage(text=prompt))
        text = raw if isinstance(raw, str) else str(raw)
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if not m:
            raise ValueError("LLM produced no JSON")
        parsed = json.loads(m.group(0))
        result = {
            "summary": parsed.get("summary", ""),
            "duplicates": parsed.get("duplicates", []) or [],
            "interactions": parsed.get("interactions", []) or [],
            "stopped_meds": parsed.get("stopped_meds", []) or [],
            "recommendations": parsed.get("recommendations", []) or [],
            "model": "gpt-5.2",
        }
    except Exception as e:
        logger.warning(f"MedRecon LLM fallback: {e}")
        result = _rule_based_fallback(current_rx, external_rx)

    result.update({
        "patient_uhid": p["uhid"],
        "current_count": len(current_rx),
        "external_count": len(external_rx),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })

    # Persist for audit / history
    record = {
        "id": f"MR-{uuid.uuid4().hex[:10]}",
        "patient_id": pid,
        "patient_uhid": p["uhid"],
        "hospital_id": p["hospital_id"],
        "generated_by": user["username"],
        **result,
    }
    await db.medication_reconciliations.insert_one(record)
    record.pop("_id", None)
    await write_audit(
        user["username"], "MEDICATION_RECONCILIATION",
        target=p["uhid"], ip=get_client_ip(request), hospital_id=p["hospital_id"],
        meta={
            "current": len(current_rx), "external": len(external_rx),
            "duplicates": len(result["duplicates"]), "interactions": len(result["interactions"]),
            "stopped": len(result["stopped_meds"]), "model": result.get("model"),
        },
    )
    result["id"] = record["id"]
    return result


@router.get("/patients/{pid}/medication-reconciliation/history")
async def reconciliation_history(
    pid: str, user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if user["role"] != "super_admin" and user.get("hospital_id") != p["hospital_id"]:
        raise HTTPException(403, "Forbidden")
    rows = await db.medication_reconciliations.find(
        {"patient_id": pid}, {"_id": 0, "duplicates": 0, "interactions": 0, "stopped_meds": 0, "recommendations": 0},
    ).sort("generated_at", -1).limit(20).to_list(20)
    return rows


# ─────── Conversational follow-up (GPT-5.2 clinical advisor) ───────
from pydantic import BaseModel  # noqa: E402


class MedReconChatIn(BaseModel):
    reconciliation_id: str
    message: str
    session_id: str | None = None  # for multi-turn continuity


@router.post("/patients/{pid}/medication-reconciliation/chat")
async def reconciliation_chat(
    pid: str, body: MedReconChatIn, request: Request,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    """Multi-turn follow-up advisor. Doctor asks clinical questions about the
    reconciliation result; we ground GPT-5.2 in the original analysis plus
    prior chat turns. Each turn pair is persisted in `db.medrecon_chats`."""
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if user["role"] != "super_admin" and user.get("hospital_id") != p["hospital_id"]:
        raise HTTPException(403, "Forbidden")

    mr = await db.medication_reconciliations.find_one(
        {"id": body.reconciliation_id, "patient_id": pid}, {"_id": 0},
    )
    if not mr:
        raise HTTPException(404, "Reconciliation not found")

    session_id = body.session_id or f"medrecon-chat-{body.reconciliation_id}"
    # Load prior turns (last 20) for this session
    prior = await db.medrecon_chats.find(
        {"session_id": session_id, "reconciliation_id": body.reconciliation_id},
        {"_id": 0},
    ).sort("created_at", 1).to_list(40)

    answer_text = ""
    model_used = "gpt-5.2"
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage

        # Compose grounding context from the original analysis (compact)
        ctx = {
            "summary": mr.get("summary"),
            "duplicates": mr.get("duplicates", []),
            "interactions": mr.get("interactions", []),
            "stopped_meds": mr.get("stopped_meds", []),
            "recommendations": mr.get("recommendations", []),
            "current_count": mr.get("current_count"),
            "external_count": mr.get("external_count"),
        }
        patient_ctx = {
            "name": p.get("name"), "age": p.get("age"),
            "gender": p.get("gender"), "allergies": p.get("allergies") or "NKDA",
        }

        chat = LlmChat(
            api_key=os.environ["EMERGENT_LLM_KEY"],
            session_id=session_id,
            system_message=(
                "You are a board-certified clinical pharmacist + AI medication-reconciliation advisor. "
                "Context: a doctor is asking follow-up questions about an AI-generated medication "
                "reconciliation report. Always ground your answer in the supplied report and patient context. "
                "Be concise (2–6 sentences), cite specific drugs, dose adjustments, monitoring parameters, "
                "or red-flag symptoms. Use plain prose (no markdown headers). If the question is outside the "
                "scope of medication management, politely decline and redirect."
                f"\n\nPATIENT: {json.dumps(patient_ctx)}"
                f"\n\nORIGINAL_RECONCILIATION: {json.dumps(ctx)[:6000]}"
            ),
        ).with_model("openai", "gpt-5.2")

        # Replay prior turns to give continuity
        for turn in prior:
            if turn["role"] == "user":
                await chat.send_message(UserMessage(text=turn["text"]))
            # The chat library tracks assistant replies internally on its session.

        raw = await chat.send_message(UserMessage(text=body.message))
        answer_text = raw if isinstance(raw, str) else str(raw)
    except Exception as e:
        logger.warning(f"MedRecon chat fallback: {e}")
        model_used = "fallback"
        answer_text = (
            "I'm unable to reach the AI advisor right now. Based on the original report: "
            f"{mr.get('summary', '')[:300]} Please consult clinical references or re-run reconciliation."
        )

    now = datetime.now(timezone.utc).isoformat()
    user_turn = {
        "id": f"MRT-{uuid.uuid4().hex[:10]}",
        "session_id": session_id, "reconciliation_id": body.reconciliation_id,
        "patient_id": pid, "hospital_id": p["hospital_id"],
        "role": "user", "text": body.message, "created_at": now, "asked_by": user["username"],
    }
    asst_turn = {
        "id": f"MRT-{uuid.uuid4().hex[:10]}",
        "session_id": session_id, "reconciliation_id": body.reconciliation_id,
        "patient_id": pid, "hospital_id": p["hospital_id"],
        "role": "assistant", "text": answer_text, "model": model_used, "created_at": now,
    }
    await db.medrecon_chats.insert_many([user_turn, asst_turn])
    await write_audit(
        user["username"], "MEDRECON_CHAT", target=p["uhid"],
        ip=get_client_ip(request), hospital_id=p["hospital_id"],
        meta={"reconciliation_id": body.reconciliation_id, "session_id": session_id, "model": model_used},
    )
    user_turn.pop("_id", None)
    asst_turn.pop("_id", None)
    return {"session_id": session_id, "model": model_used, "turns": [user_turn, asst_turn]}


@router.get("/patients/{pid}/medication-reconciliation/chat")
async def reconciliation_chat_history(
    pid: str, reconciliation_id: str,
    user=Depends(require_roles("doctor", "hospital_admin", "super_admin")),
):
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    if user["role"] != "super_admin" and user.get("hospital_id") != p["hospital_id"]:
        raise HTTPException(403, "Forbidden")
    turns = await db.medrecon_chats.find(
        {"reconciliation_id": reconciliation_id, "patient_id": pid}, {"_id": 0},
    ).sort("created_at", 1).to_list(200)
    return turns
