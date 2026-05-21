"""IoT bedside integration — auto vitals push from monitoring devices.

Two flows:
  1) Real device → POST /api/iot/vitals/{device_token}  (no JWT, validated by token)
  2) Simulator → POST /api/iot/simulate/{patient_id}  (admin-triggered for demos)

Devices registered against patients via POST /api/iot/devices."""
import uuid
import secrets
import asyncio
import random
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from core import db, get_current_user, require_roles, write_audit, get_client_ip
from ws import ws_manager

router = APIRouter()

# ───────── Models ─────────
class DeviceRegisterIn(BaseModel):
    patient_id: str
    device_type: str = "Bedside Monitor"  # Bedside Monitor / Pulse Ox / ECG
    location: Optional[str] = ""

class IoTVitalsIn(BaseModel):
    bp_sys: int
    bp_dia: int
    hr: int
    temp: float
    spo2: int
    rr: Optional[int] = 16

# ───────── Endpoints ─────────
@router.post("/iot/devices")
async def register_device(body: DeviceRegisterIn, request: Request, user=Depends(require_roles("nurse","doctor","hospital_admin","super_admin"))):
    """Provision a new IoT device for a patient. Returns device_token (used in URL path for vitals push)."""
    p = await db.patients.find_one({"id": body.patient_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    token = "dev_" + secrets.token_urlsafe(24)
    rec = {
        "id": str(uuid.uuid4()),
        "device_token": token,
        "patient_id": body.patient_id,
        "patient_uhid": p["uhid"],
        "hospital_id": p.get("hospital_id"),
        "device_type": body.device_type,
        "location": body.location,
        "registered_by": user["username"],
        "active": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_seen": None,
    }
    await db.iot_devices.insert_one(rec)
    rec.pop("_id", None)
    await write_audit(user["username"], "REGISTER iot-device", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return rec

@router.get("/iot/devices")
async def list_devices(request: Request, user=Depends(require_roles("nurse","doctor","hospital_admin","super_admin"))):
    rows = await db.iot_devices.find({"active": True}, {"_id": 0}).to_list(200)
    return rows

@router.post("/iot/vitals/{device_token}")
async def device_push_vitals(device_token: str, body: IoTVitalsIn, request: Request):
    """Endpoint hit by physical monitoring devices. NO JWT required — validated by device_token."""
    dev = await db.iot_devices.find_one({"device_token": device_token, "active": True}, {"_id": 0})
    if not dev:
        raise HTTPException(401, "Invalid or inactive device token")
    rec = {
        "id": str(uuid.uuid4()),
        "patient_id": dev["patient_id"], "patient_uhid": dev["patient_uhid"],
        "hospital_id": dev.get("hospital_id"),
        "recorded_by": f"iot:{dev['device_type']}",
        "bp_sys": body.bp_sys, "bp_dia": body.bp_dia,
        "hr": body.hr, "temp": body.temp, "spo2": body.spo2, "rr": body.rr,
        "notes": f"Auto from {dev['device_type']} ({dev.get('location','—')})",
        "ts": datetime.now(timezone.utc).isoformat(),
        "source": "iot",
    }
    await db.vitals.insert_one(rec)
    await db.iot_devices.update_one({"id": dev["id"]}, {"$set": {"last_seen": rec["ts"]}})
    rec.pop("_id", None)
    # Live push every reading to all role/hospital-matched listeners (vitals stream)
    await ws_manager.broadcast({
        "type": "vitals",
        "patient_id": dev["patient_id"], "patient_uhid": dev["patient_uhid"],
        "bp_sys": body.bp_sys, "bp_dia": body.bp_dia,
        "hr": body.hr, "temp": body.temp, "spo2": body.spo2, "rr": body.rr,
        "ts": rec["ts"], "source": dev["device_type"],
        "hospital_id": dev.get("hospital_id"),
        "target_roles": ["doctor","nurse","hospital_admin","super_admin"],
    }, target_roles=["doctor","nurse","hospital_admin","super_admin"], hospital_id=dev.get("hospital_id"))
    # Critical-vitals broadcast (same threshold as manual entry)
    if body.bp_sys < 90 or body.bp_sys > 180 or body.spo2 < 92 or body.hr > 120 or body.hr < 50:
        await ws_manager.broadcast({
            "id": f"a-{uuid.uuid4().hex[:6]}", "level": "critical",
            "msg": f"IoT alert · {dev['patient_uhid']}: BP {body.bp_sys}/{body.bp_dia}, HR {body.hr}, SpO₂ {body.spo2}%",
            "time": "just now", "ts": rec["ts"],
            "hospital_id": dev.get("hospital_id"), "target_roles": ["doctor","nurse","hospital_admin"],
        }, target_roles=["doctor","nurse","hospital_admin"], hospital_id=dev.get("hospital_id"))
    return rec

class SimulatorIn(BaseModel):
    duration_seconds: int = 30  # how long to run
    interval_seconds: int = 5
    abnormal: bool = False  # if True, generate at least one critical reading

@router.post("/iot/simulate/{patient_id}")
async def simulate_iot(patient_id: str, body: SimulatorIn, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin"))):
    """Demo simulator — pushes mock vitals on behalf of a virtual bedside device for the given patient.
    Auto-registers a one-time virtual device, then runs as a background task."""
    p = await db.patients.find_one({"id": patient_id}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    # Find or create a sim device
    dev = await db.iot_devices.find_one({"patient_id": patient_id, "device_type": "Simulator"}, {"_id": 0})
    if not dev:
        dev = {
            "id": str(uuid.uuid4()),
            "device_token": "dev_sim_" + secrets.token_urlsafe(16),
            "patient_id": patient_id, "patient_uhid": p["uhid"],
            "hospital_id": p.get("hospital_id"),
            "device_type": "Simulator", "location": "Demo Bedside",
            "registered_by": user["username"], "active": True,
            "created_at": datetime.now(timezone.utc).isoformat(), "last_seen": None,
        }
        await db.iot_devices.insert_one(dev)
        dev.pop("_id", None)

    duration = max(5, min(body.duration_seconds, 120))
    interval = max(2, min(body.interval_seconds, 15))
    iters = duration // interval

    async def runner():
        for i in range(iters):
            # generate realistic vitals; inject 1 critical if abnormal
            critical = body.abnormal and i == max(0, iters // 2)
            if critical:
                vitals = {"bp_sys": 78, "bp_dia": 50, "hr": 132, "temp": 100.4, "spo2": 88, "rr": 24}
            else:
                vitals = {
                    "bp_sys": random.randint(110, 130), "bp_dia": random.randint(70, 85),
                    "hr": random.randint(68, 95), "temp": round(random.uniform(98.0, 99.6), 1),
                    "spo2": random.randint(95, 99), "rr": random.randint(14, 18),
                }
            rec = {
                "id": str(uuid.uuid4()),
                "patient_id": patient_id, "patient_uhid": p["uhid"],
                "hospital_id": p.get("hospital_id"),
                "recorded_by": "iot:Simulator",
                "notes": "Auto from Simulator (Demo Bedside)",
                "ts": datetime.now(timezone.utc).isoformat(),
                "source": "iot",
                **vitals,
            }
            await db.vitals.insert_one(rec)
            await db.iot_devices.update_one({"id": dev["id"]}, {"$set": {"last_seen": rec["ts"]}})
            # Live push
            await ws_manager.broadcast({
                "type": "vitals",
                "patient_id": patient_id, "patient_uhid": p["uhid"],
                "bp_sys": vitals["bp_sys"], "bp_dia": vitals["bp_dia"],
                "hr": vitals["hr"], "temp": vitals["temp"], "spo2": vitals["spo2"], "rr": vitals["rr"],
                "ts": rec["ts"], "source": "Simulator",
                "hospital_id": p.get("hospital_id"),
                "target_roles": ["doctor","nurse","hospital_admin","super_admin"],
            }, target_roles=["doctor","nurse","hospital_admin","super_admin"], hospital_id=p.get("hospital_id"))
            if critical:
                await ws_manager.broadcast({
                    "id": f"a-{uuid.uuid4().hex[:6]}", "level": "critical",
                    "msg": f"IoT alert · {p['uhid']}: BP {vitals['bp_sys']}/{vitals['bp_dia']}, HR {vitals['hr']}, SpO₂ {vitals['spo2']}%",
                    "time": "just now", "ts": rec["ts"],
                    "hospital_id": p.get("hospital_id"), "target_roles": ["doctor","nurse","hospital_admin"],
                }, target_roles=["doctor","nurse","hospital_admin"], hospital_id=p.get("hospital_id"))
            await asyncio.sleep(interval)

    asyncio.create_task(runner())
    await write_audit(user["username"], "IOT_SIMULATE start", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"), meta={"duration_s": duration, "abnormal": body.abnormal})
    return {"ok": True, "device_token": dev["device_token"], "patient_uhid": p["uhid"], "iterations": iters, "interval_seconds": interval}
