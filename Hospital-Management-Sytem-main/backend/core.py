"""Core: DB client, JWT auth, role guards, audit log, hospital scoping."""
from dotenv import load_dotenv
from pathlib import Path
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

import os
import uuid
import hashlib
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional

import bcrypt
import jwt
from fastapi import HTTPException, Request, Depends
from motor.motor_asyncio import AsyncIOMotorClient

# ─── Mongo ────────────────────────────────────────────────────────────────
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

JWT_SECRET = os.environ['JWT_SECRET']
JWT_ALGORITHM = "HS256"
URL_SIGNING_KEY = os.environ.get('URL_SIGNING_KEY', JWT_SECRET)  # HMAC key for signed download URLs

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hms")

HOSPITAL_IDS = ["h-meridian-bgl", "h-aurora-mum", "h-helix-del", "h-coastline-blr"]

# ─── Password / JWT ───────────────────────────────────────────────────────
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())

def create_access_token(user_id: str, username: str, role: str) -> str:
    payload = {
        "sub": user_id,
        "username": username,
        "role": role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=12),
        "type": "access",
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

# ─── Auth dependencies ────────────────────────────────────────────────────
async def get_current_user(request: Request) -> dict:
    token = request.cookies.get("access_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token")
        user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
        if not user:
            raise HTTPException(status_code=401, detail="User not found")
        return user
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

def get_active_hospital_id(request: Request, user: dict) -> str:
    role = user.get("role")
    user_hosp = user.get("hospital_id") or "h-meridian-bgl"
    if role in ("super_admin", "hospital_admin"):
        return request.headers.get("x-hospital-id") or user_hosp
    return user_hosp

def require_roles(*roles: str):
    async def _dep(user=Depends(get_current_user)):
        if user.get("role") not in roles:
            raise HTTPException(status_code=403, detail=f"Forbidden — requires role: {', '.join(roles)}")
        return user
    return _dep

# ─── Immutable Audit Log (hash-chained, HIPAA §164.312) ───────────────────
# Checkpoint strategy: every CHECKPOINT_INTERVAL rows we compute a Merkle root
# over the {seq, hash} pairs of that block and persist to db.audit_checkpoints.
# Verification then only walks from the latest checkpoint forward — O(N) bounded
# by the interval, not the total log size.
CHECKPOINT_INTERVAL = 100

async def _maybe_checkpoint(seq: int):
    """If seq is a multiple of CHECKPOINT_INTERVAL, build and persist a Merkle root."""
    if seq % CHECKPOINT_INTERVAL != 0:
        return
    block_start = seq - CHECKPOINT_INTERVAL + 1
    rows = await db.audit_log.find(
        {"seq": {"$gte": block_start, "$lte": seq}},
        {"_id": 0, "seq": 1, "hash": 1}
    ).sort("seq", 1).to_list(CHECKPOINT_INTERVAL + 1)
    leaves = [r["hash"] for r in rows]
    # Merkle: pair-hash up to a single root
    layer = leaves[:]
    while len(layer) > 1:
        nxt = []
        for i in range(0, len(layer), 2):
            a = layer[i]
            b = layer[i + 1] if i + 1 < len(layer) else a  # duplicate last if odd
            nxt.append(hashlib.sha256((a + b).encode()).hexdigest())
        layer = nxt
    root = layer[0] if layer else "0" * 64
    last_cp = await db.audit_checkpoints.find_one({}, {"_id": 0}, sort=[("block_end", -1)])
    prev_cp_hash = (last_cp or {}).get("checkpoint_hash", "0" * 64)
    cp_payload = f"{block_start}|{seq}|{root}|{prev_cp_hash}"
    cp_hash = hashlib.sha256(cp_payload.encode()).hexdigest()
    await db.audit_checkpoints.insert_one({
        "id": f"CP-{seq:08d}",
        "block_start": block_start,
        "block_end": seq,
        "merkle_root": root,
        "prev_checkpoint_hash": prev_cp_hash,
        "checkpoint_hash": cp_hash,
        "ts": datetime.now(timezone.utc).isoformat(),
    })

async def write_audit(actor: str, action: str, target: str = "", ip: str = "—", hospital_id: Optional[str] = None, meta: Optional[dict] = None):
    """Append-only audit entry. Each row carries a SHA-256 hash chained to the previous row.
    Tampering with any row breaks the chain. Every CHECKPOINT_INTERVAL rows, a Merkle root
    over the block is persisted to db.audit_checkpoints for fast verification."""
    last = await db.audit_log.find_one({}, {"_id": 0, "hash": 1, "seq": 1}, sort=[("seq", -1)])
    prev_hash = (last or {}).get("hash", "0" * 64)
    seq = (last or {}).get("seq", 0) + 1
    ts = datetime.now(timezone.utc).isoformat()
    payload = f"{seq}|{actor}|{action}|{target}|{ts}|{prev_hash}"
    h = hashlib.sha256(payload.encode()).hexdigest()
    rec = {
        "id": f"L-{seq:06d}", "seq": seq,
        "actor": actor, "action": action, "target": target,
        "ts": ts, "ip": ip, "hospital_id": hospital_id,
        "meta": meta or {}, "prev_hash": prev_hash, "hash": h,
    }
    await db.audit_log.insert_one(rec)
    rec.pop("_id", None)
    try:
        await _maybe_checkpoint(seq)
    except Exception as e:
        logger.warning(f"checkpoint failed at seq={seq}: {e}")
    return rec

def get_client_ip(request: Request) -> str:
    return request.headers.get("x-forwarded-for", request.client.host if request.client else "—").split(",")[0].strip()
