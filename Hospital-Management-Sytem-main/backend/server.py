"""HMS — slim entry. All routes live in routers/*. Keeps WS endpoint + startup wiring here."""
import asyncio
from datetime import datetime, timezone
from typing import Optional

import jwt
from fastapi import FastAPI, APIRouter, WebSocket, WebSocketDisconnect, Query
from starlette.middleware.cors import CORSMiddleware

from core import db, JWT_SECRET, JWT_ALGORITHM, logger
from seed import (
    seed_users, seed_hospitals, seed_patients, seed_pharmacy, seed_opd,
    seed_lab_results, migrate_hospital_ids, seed_prescriptions_and_claims, link_patient_user,
    seed_ot_rooms, seed_alerts,
)
from storage import init_storage
from ws import ws_manager, alert_broadcaster
from routers import auth, patients, clinical, labs, pharmacy, billing, admin, portal, discharge, iot, interop, attestation, webhooks, sso, status as status_router, abdm, medrecon

app = FastAPI(title="Hospital Management System")
api = APIRouter(prefix="/api")

api.include_router(auth.router)
api.include_router(patients.router)
api.include_router(clinical.router)
api.include_router(labs.router)
api.include_router(pharmacy.router)
api.include_router(billing.router)
api.include_router(admin.router)
api.include_router(portal.router)
api.include_router(discharge.router)
api.include_router(iot.router)
api.include_router(interop.router)
api.include_router(attestation.router)
api.include_router(webhooks.router)
api.include_router(sso.router)
api.include_router(status_router.router)
api.include_router(abdm.router)
api.include_router(medrecon.router)

@api.get("/")
async def root():
    return {"service": "Hospital Management System", "status": "operational"}

app.include_router(api)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ───────── WebSocket alerts ─────────
@app.websocket("/api/ws/alerts")
async def ws_alerts(ws: WebSocket, token: Optional[str] = Query(None), hospital_id: Optional[str] = Query(None)):
    if not token:
        await ws.close(code=4401); return
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except Exception:
        await ws.close(code=4401); return
    user = await db.users.find_one({"id": payload.get("sub")}, {"_id": 0})
    if not user:
        await ws.close(code=4401); return
    role = user.get("role")
    user_hosp = user.get("hospital_id", "h-meridian-bgl")
    effective_hosp = hospital_id if role in ("super_admin", "hospital_admin") and hospital_id else user_hosp
    meta = {"role": role, "hospital_id": effective_hosp, "username": user.get("username")}
    await ws_manager.connect(ws, meta)
    try:
        await ws.send_json({
            "id": "a-welcome", "level": "info",
            "msg": f"Real-time stream connected · scope: {role} @ {effective_hosp}",
            "time": "now", "ts": datetime.now(timezone.utc).isoformat(),
            "hospital_id": effective_hosp, "target_roles": [role],
        })
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)

@app.on_event("startup")
async def on_startup():
    # ── Indexes ──
    await db.users.create_index("username", unique=True)
    await db.patients.create_index("uhid", unique=True)
    await db.pharmacy.create_index("sku", unique=True)
    await db.lab_results.create_index("order_id", unique=True)
    await db.lab_attachments.create_index("order_id")
    await db.prescriptions.create_index("patient_id")
    await db.claims.create_index("patient_id")
    await db.patients.create_index("hospital_id")
    await db.opd_visits.create_index("hospital_id")
    await db.lab_results.create_index("hospital_id")
    # NEW (P0): compound index for patient lab-report scan + status filter
    await db.lab_results.create_index([("patient_uhid", 1), ("status", 1)])
    await db.appointments.create_index([("doctor_username", 1), ("start_time", 1)])
    await db.appointments.create_index("hospital_id")
    await db.appointments.create_index("patient_id")
    await db.vitals.create_index([("patient_id", 1), ("ts", -1)])
    await db.audit_log.create_index("seq", unique=True)
    await db.audit_log.create_index([("ts", -1)])
    await db.audit_checkpoints.create_index("block_end", unique=True)
    await db.iot_devices.create_index("device_token", unique=True)
    await db.iot_devices.create_index("patient_id")
    await db.fhir_api_keys.create_index("key_hash", unique=True)
    await db.fhir_webhooks.create_index("id", unique=True)
    await db.fhir_webhooks.create_index("events")
    await db.fhir_webhook_deliveries.create_index([("webhook_id", 1), ("ts", -1)])
    await db.fhir_webhook_deliveries.create_index("id")
    # ABDM
    await db.abdm_consents.create_index([("hospital_id", 1), ("created_at", -1)])
    await db.abdm_consents.create_index("id", unique=True)
    await db.abdm_otp_sessions.create_index("txn_id", unique=True)
    await db.abdm_otp_sessions.create_index("created_at", expireAfterSeconds=900)  # 15-min TTL
    await db.patients.create_index("abha_number", sparse=True)
    await db.medication_reconciliations.create_index([("patient_id", 1), ("generated_at", -1)])
    await db.medication_reconciliations.create_index("id", unique=True)
    await db.login_attempts.create_index([("key", 1), ("kind", 1)], unique=True)
    # ── Seeds ──
    await seed_users()
    await seed_hospitals()
    await seed_patients()
    await seed_pharmacy()
    await seed_opd()
    await seed_lab_results()
    await migrate_hospital_ids()
    await seed_prescriptions_and_claims()
    await seed_ot_rooms()
    await seed_alerts()
    await link_patient_user()
    init_storage()
    asyncio.create_task(alert_broadcaster())

    # ABDM consent expiry sweeper — runs every 5 minutes
    async def _abdm_expiry_loop():
        from routers.abdm import expire_consents_sweep
        while True:
            try:
                n = await expire_consents_sweep()
                if n:
                    logger.info(f"ABDM sweeper: flipped {n} consent(s) to EXPIRED")
            except Exception as e:
                logger.warning(f"ABDM sweeper error: {e}")
            await asyncio.sleep(300)
    asyncio.create_task(_abdm_expiry_loop())

    logger.info("HMS startup complete — modular routers + multi-tenant seeds + audit chain + WS broadcaster running")

@app.on_event("shutdown")
async def on_shutdown():
    from core import client
    client.close()
