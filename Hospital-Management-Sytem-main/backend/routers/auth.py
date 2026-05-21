"""Auth: login, logout, me, with brute-force lockout."""
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from core import db, verify_password, create_access_token, get_current_user, write_audit, get_client_ip
from models import LoginIn

router = APIRouter()

# brute-force: 5 failed attempts in 15 min → 15-min lockout
# Counter is keyed BOTH by username AND by IP (to prevent username enumeration).
MAX_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
WINDOW_MINUTES = 15
IP_MAX_ATTEMPTS = 12  # higher per-IP threshold (allows multiple users from one office NAT)

async def _check_locked(key: str, kind: str, now: datetime):
    lk = await db.login_attempts.find_one({"key": key, "kind": kind}, {"_id": 0})
    if lk and lk.get("locked_until"):
        until = datetime.fromisoformat(lk["locked_until"])
        if until > now:
            remaining = int((until - now).total_seconds() / 60) + 1
            raise HTTPException(status_code=429, detail=f"Locked. Try again in {remaining} min.")
    return lk

async def _record_failure(key: str, kind: str, ip: str, threshold: int, now: datetime, lk: dict | None):
    window_start = now - timedelta(minutes=WINDOW_MINUTES)
    recent = (lk or {}).get("recent_failures", [])
    recent = [t for t in recent if datetime.fromisoformat(t) > window_start]
    recent.append(now.isoformat())
    update = {"recent_failures": recent, "last_ip": ip, "key": key, "kind": kind}
    locked = False
    if len(recent) >= threshold:
        update["locked_until"] = (now + timedelta(minutes=LOCKOUT_MINUTES)).isoformat()
        update["recent_failures"] = []
        locked = True
    await db.login_attempts.update_one({"key": key, "kind": kind}, {"$set": update}, upsert=True)
    return locked

@router.post("/auth/login")
async def login(body: LoginIn, request: Request, response: Response):
    ip = get_client_ip(request)
    uname = body.username.lower().strip()
    now = datetime.now(timezone.utc)

    # Check both username and IP locks
    lk_user = await _check_locked(uname, "user", now)
    lk_ip = await _check_locked(ip, "ip", now)

    user = await db.users.find_one({"username": uname})
    if not user or not verify_password(body.password, user["password_hash"]):
        u_locked = await _record_failure(uname, "user", ip, MAX_ATTEMPTS, now, lk_user)
        ip_locked = await _record_failure(ip, "ip", ip, IP_MAX_ATTEMPTS, now, lk_ip)
        if u_locked:
            await write_audit(uname, "AUTH_LOCKED", target=f"user/{ip}", ip=ip, meta={"after": MAX_ATTEMPTS})
            raise HTTPException(status_code=429, detail=f"Too many failed attempts. Locked for {LOCKOUT_MINUTES} min.")
        if ip_locked:
            await write_audit("system", "AUTH_LOCKED", target=f"ip/{ip}", ip=ip, meta={"after": IP_MAX_ATTEMPTS})
            raise HTTPException(status_code=429, detail=f"Too many failed attempts from this IP. Locked for {LOCKOUT_MINUTES} min.")
        await write_audit(uname, "AUTH_FAIL", target=ip, ip=ip)
        raise HTTPException(status_code=401, detail="Invalid username or password")

    # success → clear failures (both keys)
    await db.login_attempts.update_one({"key": uname, "kind": "user"}, {"$set": {"recent_failures": [], "locked_until": None, "last_ip": ip}}, upsert=True)
    await db.login_attempts.update_one({"key": ip, "kind": "ip"}, {"$set": {"recent_failures": [], "locked_until": None}}, upsert=True)
    token = create_access_token(user["id"], user["username"], user["role"])
    await write_audit(user["username"], "AUTH_SUCCESS", target=ip, ip=ip, hospital_id=user.get("hospital_id"))
    return {
        "access_token": token,
        "user": {
            "id": user["id"], "username": user["username"], "role": user["role"],
            "name": user["name"], "email": user["email"],
            "hospital_id": user.get("hospital_id", "h-meridian-bgl"),
            "linked_patient_id": user.get("linked_patient_id"),
        },
    }

@router.get("/auth/me")
async def me(user=Depends(get_current_user)):
    return user

@router.post("/auth/logout")
async def logout(response: Response, user=Depends(get_current_user)):
    response.delete_cookie("access_token", path="/")
    await write_audit(user["username"], "AUTH_LOGOUT", hospital_id=user.get("hospital_id"))
    return {"ok": True}
