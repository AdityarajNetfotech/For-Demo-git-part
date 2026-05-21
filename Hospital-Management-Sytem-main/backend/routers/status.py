"""Public system status — no auth required.

Powers the /status marketing/transparency page. All data is aggregated, never
PHI. Cached in-memory for 15s so partner dashboards polling every 30s can't
hammer the DB.
"""
import time
from datetime import datetime, timezone, timedelta
from typing import Dict, Any

from fastapi import APIRouter

from core import db, logger

router = APIRouter()

# Module-level start time — captured when the process boots
_BOOT_TS = time.time()
_BOOT_ISO = datetime.now(timezone.utc).isoformat()

# Cache to avoid hammering MongoDB (TTL 15s)
_CACHE: Dict[str, Any] = {"value": None, "exp": 0.0}
_CACHE_TTL = 15.0

# SDK versions — bumped at the same time as the npm/PyPI publish
SDK_VERSIONS = {
    "python": "1.0.0",  # meridian-webhook-verifier
    "node": "1.0.0",    # @meridian/webhook-verifier
}

# Backend semver — bumped on each release tag
BACKEND_VERSION = "1.0.0"


def _fmt_uptime(seconds: float) -> str:
    s = int(seconds)
    days, rem = divmod(s, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


@router.get("/status")
async def public_status():
    """Public health endpoint. Returns operational | degraded | outage."""
    now = time.time()
    if _CACHE["value"] is not None and now < _CACHE["exp"]:
        return _CACHE["value"]

    uptime_s = now - _BOOT_TS

    # MongoDB ping + latency
    mongo_status = "operational"
    mongo_latency_ms = None
    mongo_version = None
    try:
        t0 = time.time()
        await db.command("ping")
        mongo_latency_ms = round((time.time() - t0) * 1000, 1)
        try:
            info = await db.command("buildInfo")
            mongo_version = info.get("version")
        except Exception:
            mongo_version = "unknown"
    except Exception as e:
        mongo_status = "outage"
        logger.warning(f"status: mongo ping failed: {e}")

    # Audited API events in last 24h (reuses /sla aggregation)
    events_24h = None
    if mongo_status == "operational":
        try:
            since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
            events_24h = await db.audit_log.count_documents({"ts": {"$gte": since}})
        except Exception:
            events_24h = None

    # Webhook delivery success rate (last 200 deliveries)
    webhook_success_rate = None
    webhook_recent = None
    if mongo_status == "operational":
        try:
            cur = db.fhir_webhook_deliveries.find({}, {"_id": 0, "ok": 1}).sort("ts", -1).limit(200)
            rows = await cur.to_list(200)
            if rows:
                webhook_recent = len(rows)
                webhook_success_rate = round(sum(1 for r in rows if r.get("ok")) * 100 / len(rows), 1)
        except Exception:
            pass

    # Top-level status
    top_status = "operational"
    if mongo_status == "outage":
        top_status = "outage"
    elif (mongo_latency_ms is not None and mongo_latency_ms > 200) or \
         (webhook_success_rate is not None and webhook_success_rate < 90):
        top_status = "degraded"

    payload = {
        "status": top_status,
        "service": "Meridian HMS",
        "version": BACKEND_VERSION,
        "uptime_seconds": int(uptime_s),
        "uptime_human": _fmt_uptime(uptime_s),
        "started_at": _BOOT_ISO,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "components": {
            "api": {"status": "operational"},
            "mongodb": {
                "status": mongo_status,
                "latency_ms": mongo_latency_ms,
                "version": mongo_version,
            },
            "webhooks": {
                "status": "operational" if (webhook_success_rate is None or webhook_success_rate >= 90) else "degraded",
                "success_rate_pct": webhook_success_rate,
                "sample_size": webhook_recent,
            },
        },
        "metrics": {
            "audit_events_24h": events_24h,
        },
        "sdks": {
            "python": {
                "name": "meridian-webhook-verifier",
                "version": SDK_VERSIONS["python"],
                "registry": "https://pypi.org/project/meridian-webhook-verifier/",
            },
            "node": {
                "name": "@meridian/webhook-verifier",
                "version": SDK_VERSIONS["node"],
                "registry": "https://www.npmjs.com/package/@meridian/webhook-verifier",
            },
        },
    }
    _CACHE["value"] = payload
    _CACHE["exp"] = now + _CACHE_TTL
    return payload
