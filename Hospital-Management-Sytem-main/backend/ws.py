"""WebSocket alert manager + background broadcaster."""
import asyncio
import uuid
import random
from datetime import datetime, timezone
from typing import Dict, List, Optional

from fastapi import WebSocket

from core import HOSPITAL_IDS, db

class WSManager:
    def __init__(self):
        self.connections: Dict[WebSocket, Dict[str, str]] = {}

    async def connect(self, ws: WebSocket, meta: dict):
        await ws.accept()
        self.connections[ws] = meta

    def disconnect(self, ws: WebSocket):
        self.connections.pop(ws, None)

    async def broadcast(self, message: dict, target_roles: Optional[List[str]] = None, hospital_id: Optional[str] = None):
        dead = []
        for ws, meta in self.connections.items():
            try:
                if hospital_id and meta.get("hospital_id") and meta["hospital_id"] != hospital_id:
                    continue
                if target_roles and meta.get("role") not in target_roles:
                    continue
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for d in dead:
            self.disconnect(d)

ws_manager = WSManager()

ALERT_TEMPLATES = [
    {"level": "critical", "msg_template": "ICU-{n} vitals: BP {bp} — patient destabilizing", "roles": ["doctor","nurse","hospital_admin","super_admin"]},
    {"level": "warning",  "msg_template": "OT-{n} consumables: Sutures running low ({k} left)", "roles": ["doctor","nurse","hospital_admin","super_admin"]},
    {"level": "warning",  "msg_template": "Pharmacy stock-out: {drug} in {d} days", "roles": ["pharmacist","hospital_admin","super_admin"]},
    {"level": "info",     "msg_template": "Lab result ready: Patient UH{u} ({test})", "roles": ["doctor","lab_tech","nurse","hospital_admin","super_admin"]},
    {"level": "critical", "msg_template": "Diagnostic Vision flag: {flag} on CT-{n}", "roles": ["doctor","lab_tech","hospital_admin","super_admin"]},
    {"level": "info",     "msg_template": "Discharge cleared: UH{u} → {dept}", "roles": ["doctor","nurse","receptionist","hospital_admin","super_admin"]},
    {"level": "warning",  "msg_template": "Patient {uhid}: HR sustained > 120 bpm for 5 min", "roles": ["doctor","nurse","hospital_admin","super_admin"]},
    {"level": "info",     "msg_template": "Insurance pre-auth received for CL-{cl}", "roles": ["insurance","hospital_admin","super_admin"]},
]

async def alert_broadcaster():
    rng = random.Random()
    while True:
        await asyncio.sleep(25)
        if not ws_manager.connections:
            continue
        t = rng.choice(ALERT_TEMPLATES)
        target_hospital = rng.choice(HOSPITAL_IDS)
        msg = t["msg_template"].format(
            n=rng.randint(1, 9),
            bp=f"{rng.randint(70,90)}/{rng.randint(45,60)}",
            k=rng.randint(3, 15),
            drug=rng.choice(["Salbutamol", "Insulin", "Heparin", "Adrenaline"]),
            d=rng.randint(2, 8),
            u=2026000 + rng.randint(0, 47),
            uhid=f"UH{2026000 + rng.randint(0, 47)}",
            test=rng.choice(["CBC", "LFT", "CT Brain", "MRI"]),
            flag=rng.choice(["Brain Hemorrhage", "Consolidation", "Mass Lesion"]),
            dept=rng.choice(["Cardiology", "Neurology", "Pediatrics"]),
            cl=rng.randint(9000, 9999),
        )
        alert_msg = {
            "id": f"a-{uuid.uuid4().hex[:6]}",
            "level": t["level"],
            "msg": msg,
            "time": "just now",
            "ts": datetime.now(timezone.utc).isoformat(),
            "hospital_id": target_hospital,
            "target_roles": t["roles"],
        }
        # Persist to db.alerts_log so dashboard can show real history
        try:
            await db.alerts_log.insert_one({
                "id": alert_msg["id"], "level": alert_msg["level"], "msg": alert_msg["msg"],
                "hospital_id": target_hospital, "ts": alert_msg["ts"],
            })
        except Exception:
            pass
        await ws_manager.broadcast(alert_msg, target_roles=t["roles"], hospital_id=target_hospital)
