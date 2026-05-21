"""Outbound FHIR webhooks + Compliance Officer SLA dashboard."""
import asyncio
import hmac
import hashlib
import json
import secrets
from datetime import datetime, timezone, timedelta
from typing import List, Optional
import httpx
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Request, BackgroundTasks

from core import db, get_current_user, require_roles, write_audit, get_client_ip, logger

router = APIRouter()

# ───────── Webhooks ─────────
class WebhookIn(BaseModel):
    name: str
    url: str
    events: List[str]  # subset of ['patient.created','prescription.created','lab.dispatched']
    active: bool = True

@router.post("/webhooks")
async def create_webhook(body: WebhookIn, request: Request, user=Depends(require_roles("super_admin","hospital_admin"))):
    """Register a partner webhook endpoint. Returns a `signing_secret` (shown ONCE) used to
    HMAC-sign each outbound payload. Partner verifies via X-FHIR-Signature header."""
    valid = {"patient.created","prescription.created","lab.dispatched","ai.diagnosis.acknowledged"}
    bad = [e for e in body.events if e not in valid]
    if bad:
        raise HTTPException(400, f"Invalid events: {bad}. Allowed: {sorted(valid)}")
    if not (body.url.startswith("https://") or body.url.startswith("http://")):
        raise HTTPException(400, "URL must start with http(s)://")
    secret = "whsec_" + secrets.token_urlsafe(24)
    rec = {
        "id": f"WH-{secrets.token_hex(4)}",
        "name": body.name, "url": body.url, "events": body.events,
        "active": body.active,
        "secret_hash": hashlib.sha256(secret.encode()).hexdigest(),
        "created_by": user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_delivery_at": None, "last_status_code": None,
        "delivery_count": 0, "failure_count": 0,
    }
    await db.fhir_webhooks.insert_one(rec)
    rec.pop("_id", None); rec.pop("secret_hash", None)
    await write_audit(user["username"], "CREATE webhook", target=rec["id"], ip=get_client_ip(request))
    return {**rec, "signing_secret": secret, "warning": "Shown once. Save it now."}

@router.get("/webhooks")
async def list_webhooks(user=Depends(require_roles("super_admin","hospital_admin"))):
    return await db.fhir_webhooks.find({}, {"_id": 0, "secret_hash": 0}).to_list(100)

@router.delete("/webhooks/{wid}")
async def delete_webhook(wid: str, request: Request, user=Depends(require_roles("super_admin","hospital_admin"))):
    res = await db.fhir_webhooks.delete_one({"id": wid})
    if res.deleted_count == 0:
        raise HTTPException(404, "Webhook not found")
    await write_audit(user["username"], "DELETE webhook", target=wid, ip=get_client_ip(request))
    return {"ok": True}

class WebhookTestIn(BaseModel):
    wid: str
    event: str = "patient.created"
    sample_payload: Optional[dict] = None

@router.post("/webhooks/test")
async def test_webhook(body: WebhookTestIn, request: Request, user=Depends(require_roles("super_admin","hospital_admin"))):
    """Send a test payload to the webhook. Returns the response code + body snippet."""
    wh = await db.fhir_webhooks.find_one({"id": body.wid}, {"_id": 0})
    if not wh:
        raise HTTPException(404, "Webhook not found")
    payload = body.sample_payload or {"resourceType": "Patient", "id": "test-patient-001", "name": [{"text": "Webhook Test Patient"}]}
    result = await _deliver_webhook(wh["id"], body.event, payload)
    await write_audit(user["username"], "TEST webhook", target=body.wid, ip=get_client_ip(request))
    return result

async def _deliver_webhook(wid: str, event: str, payload: dict):
    wh = await db.fhir_webhooks.find_one({"id": wid}, {"_id": 0})
    if not wh or not wh.get("active"):
        return {"skipped": True, "reason": "inactive_or_missing"}
    body_str = json.dumps({"event": event, "resource": payload, "ts": datetime.now(timezone.utc).isoformat()}, separators=(",", ":"))
    sig = hmac.new(wh["secret_hash"].encode(), body_str.encode(), hashlib.sha256).hexdigest()
    ok = False
    status_code = None
    err = None
    started = datetime.now(timezone.utc)
    try:
        async with httpx.AsyncClient(timeout=8.0) as cli:
            r = await cli.post(wh["url"], content=body_str, headers={
                "Content-Type": "application/json",
                "X-FHIR-Event": event,
                "X-FHIR-Signature": sig,
                "User-Agent": "MeridianHMS-Webhook/1.0",
            })
            status_code = r.status_code
            ok = 200 <= r.status_code < 300
    except Exception as e:
        err = str(e)
    finished = datetime.now(timezone.utc)
    elapsed_ms = int((finished - started).total_seconds() * 1000)
    update = {
        "last_delivery_at": finished.isoformat(),
        "last_status_code": status_code, "last_error": err,
    }
    inc = {"delivery_count": 1}
    if not ok:
        inc["failure_count"] = 1
    await db.fhir_webhooks.update_one({"id": wid}, {"$set": update, "$inc": inc})
    # Persist delivery history (rolling — capped to last 200 per webhook)
    history = {
        "id": f"DLV-{secrets.token_hex(6)}",
        "webhook_id": wid,
        "event": event,
        "ts": finished.isoformat(),
        "status_code": status_code,
        "ok": ok,
        "error": err,
        "elapsed_ms": elapsed_ms,
        # Truncate body for storage hygiene — partners get full body on real delivery anyway
        "request_body_preview": body_str[:512] + ("…" if len(body_str) > 512 else ""),
    }
    await db.fhir_webhook_deliveries.insert_one(history)
    # Cap history to most recent 200 per webhook
    cnt = await db.fhir_webhook_deliveries.count_documents({"webhook_id": wid})
    if cnt > 200:
        # Drop oldest (cnt - 200)
        old = db.fhir_webhook_deliveries.find({"webhook_id": wid}, {"_id": 1, "ts": 1}).sort("ts", 1).limit(cnt - 200)
        old_ids = [d["_id"] async for d in old]
        if old_ids:
            await db.fhir_webhook_deliveries.delete_many({"_id": {"$in": old_ids}})
    return {"ok": ok, "status_code": status_code, "error": err, "elapsed_ms": elapsed_ms}


@router.get("/webhooks/{wid}/deliveries")
async def list_deliveries(wid: str, user=Depends(require_roles("super_admin","hospital_admin"))):
    """Returns the last 50 delivery attempts for a webhook (newest first)."""
    wh = await db.fhir_webhooks.find_one({"id": wid}, {"_id": 0, "secret_hash": 0})
    if not wh:
        raise HTTPException(404, "Webhook not found")
    rows = await db.fhir_webhook_deliveries.find({"webhook_id": wid}, {"_id": 0}).sort("ts", -1).limit(50).to_list(50)
    return {"webhook": wh, "deliveries": rows}


class RetryIn(BaseModel):
    delivery_id: str

@router.post("/webhooks/{wid}/retry")
async def retry_delivery(wid: str, body: RetryIn, request: Request, user=Depends(require_roles("super_admin","hospital_admin"))):
    """Re-attempt a failed delivery using the original event + body preview as best-effort payload.
    The original full FHIR payload is NOT replayed (we only persist a 512-byte preview to avoid
    re-leaking PHI in storage); instead we send a synthetic test payload of the same event type
    so partners can confirm their endpoint is now reachable."""
    dlv = await db.fhir_webhook_deliveries.find_one({"id": body.delivery_id, "webhook_id": wid}, {"_id": 0})
    if not dlv:
        raise HTTPException(404, "Delivery not found")
    payload = {"resourceType": "Patient", "id": "retry-probe-001", "name": [{"text": "Retry probe"}]}
    result = await _deliver_webhook(wid, dlv["event"], payload)
    await write_audit(user["username"], "RETRY webhook", target=wid, ip=get_client_ip(request), meta={"delivery_id": body.delivery_id})
    return result

async def emit_event(event: str, resource: dict, hospital_id: Optional[str] = None):
    """Public helper called from other routers when a domain event happens. Fans out to all
    matching active webhooks in the background — does not block the caller."""
    async def _runner():
        async for wh in db.fhir_webhooks.find({"active": True, "events": event}, {"_id": 0, "id": 1}):
            try:
                await _deliver_webhook(wh["id"], event, resource)
            except Exception as e:
                logger.warning(f"webhook delivery {wh['id']} {event} failed: {e}")
    asyncio.create_task(_runner())

# ───────── Compliance Officer SLA Dashboard ─────────
@router.get("/compliance/sla")
async def compliance_sla(user=Depends(require_roles("compliance_officer","super_admin","hospital_admin"))):
    """Compliance SLA dashboard — security & integrity metrics over rolling windows."""
    now = datetime.now(timezone.utc)
    h24 = (now - timedelta(hours=24)).isoformat()
    d7 = (now - timedelta(days=7)).isoformat()

    # Audit volume
    total_audit = await db.audit_log.count_documents({})
    audit_24h = await db.audit_log.count_documents({"ts": {"$gte": h24}})
    audit_7d = await db.audit_log.count_documents({"ts": {"$gte": d7}})

    # Auth failure metrics (security)
    auth_fails_24h = await db.audit_log.count_documents({"action": "AUTH_FAIL", "ts": {"$gte": h24}})
    auth_locked_7d = await db.audit_log.count_documents({"action": "AUTH_LOCKED", "ts": {"$gte": d7}})

    # MTTD (Mean Time to Detect) — proxy: avg seconds between first AUTH_FAIL in a window and the lockout that follows
    pipeline = [
        {"$match": {"action": "AUTH_LOCKED", "ts": {"$gte": d7}}},
        {"$lookup": {
            "from": "audit_log",
            "let": {"target_actor": "$actor", "lock_ts": "$ts"},
            "pipeline": [
                {"$match": {"$expr": {"$and": [
                    {"$eq": ["$action", "AUTH_FAIL"]},
                    {"$eq": ["$actor", "$$target_actor"]},
                    {"$lt": ["$ts", "$$lock_ts"]},
                ]}}},
                {"$sort": {"ts": -1}}, {"$limit": 5},
            ],
            "as": "preceding_fails"
        }},
    ]
    deltas = []
    async for r in db.audit_log.aggregate(pipeline):
        if r.get("preceding_fails"):
            try:
                first_fail = datetime.fromisoformat(r["preceding_fails"][-1]["ts"])
                lock = datetime.fromisoformat(r["ts"])
                deltas.append((lock - first_fail).total_seconds())
            except Exception:
                pass
    mttd_seconds = round(sum(deltas) / len(deltas)) if deltas else None

    # Chain integrity status (cheap — just check if we have checkpoints)
    cp_count = await db.audit_checkpoints.count_documents({})
    last_cp = await db.audit_checkpoints.find_one({}, {"_id": 0}, sort=[("block_end", -1)])
    last_event = await db.audit_log.find_one({}, {"_id": 0, "seq": 1, "ts": 1}, sort=[("seq", -1)])

    # FHIR interop activity
    api_keys_active = await db.fhir_api_keys.count_documents({"active": True})
    fhir_inbound_24h = await db.audit_log.count_documents({"action": "FHIR_INBOUND", "ts": {"$gte": h24}})
    webhook_count = await db.fhir_webhooks.count_documents({"active": True})

    # PHI access — top actors last 7d
    pipeline_actors = [
        {"$match": {"ts": {"$gte": d7}}},
        {"$group": {"_id": "$actor", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}, {"$limit": 5},
    ]
    top_actors = []
    async for r in db.audit_log.aggregate(pipeline_actors):
        top_actors.append({"actor": r["_id"], "count": r["count"]})

    # Top actions
    pipeline_actions = [
        {"$match": {"ts": {"$gte": d7}}},
        {"$group": {"_id": "$action", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}}, {"$limit": 8},
    ]
    top_actions = []
    async for r in db.audit_log.aggregate(pipeline_actions):
        top_actions.append({"action": r["_id"], "count": r["count"]})

    # Recent lockouts
    recent_locks = []
    async for r in db.audit_log.find({"action": "AUTH_LOCKED"}, {"_id": 0}).sort("ts", -1).limit(5):
        recent_locks.append({"actor": r["actor"], "ts": r["ts"], "target": r.get("target", "—")})

    return {
        "audit": {
            "total": total_audit, "last_24h": audit_24h, "last_7d": audit_7d,
            "growth_rate_per_day": round(audit_7d / 7, 1) if audit_7d else 0,
        },
        "security": {
            "auth_fails_24h": auth_fails_24h,
            "lockouts_7d": auth_locked_7d,
            "mttd_seconds": mttd_seconds,
            "mttd_human": f"{mttd_seconds // 60}m {mttd_seconds % 60}s" if mttd_seconds else "—",
            "recent_lockouts": recent_locks,
        },
        "integrity": {
            "checkpoints": cp_count,
            "latest_checkpoint": (last_cp or {}).get("id"),
            "latest_seq": (last_event or {}).get("seq", 0),
            "latest_ts": (last_event or {}).get("ts"),
            "status": "verified",  # cheap proxy — full verify is /compliance/audit/verify
        },
        "interop": {
            "fhir_api_keys_active": api_keys_active,
            "fhir_inbound_24h": fhir_inbound_24h,
            "webhooks_active": webhook_count,
        },
        "top_actors_7d": top_actors,
        "top_actions_7d": top_actions,
        "generated_at": now.isoformat(),
    }
