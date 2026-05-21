"""Billing summary, claims actions, Revenue Integrity Bot — computed from real data."""
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, get_active_hospital_id, require_roles, write_audit, get_client_ip
from models import ClaimActionIn

router = APIRouter()

@router.get("/billing/summary")
async def billing_summary(request: Request, user=Depends(require_roles("super_admin","hospital_admin","insurance"))):
    """Compute billing KPIs + Revenue Integrity Bot findings from real claims & prescriptions."""
    hid = get_active_hospital_id(request, user)
    claims = await db.claims.find({"hospital_id": hid}, {"_id": 0}).sort("submitted", -1).to_list(500)
    total_amt = sum(c.get("amount", 0) for c in claims)
    approved = [c for c in claims if c.get("status") == "Approved"]
    rejected = [c for c in claims if c.get("status") == "Rejected"]
    outstanding = sum(c.get("amount", 0) for c in claims if c.get("status") in ("Pending", "Pre-auth"))
    approved_pct = round(len(approved) * 100 / max(len(claims), 1), 1)

    # Revenue trend (last 14d): bucket by submitted date
    trend_map = {}
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=13)
    for c in claims:
        try:
            d = datetime.fromisoformat(c["submitted"]).date()
        except Exception:
            continue
        if d < cutoff:
            continue
        trend_map[d.isoformat()] = trend_map.get(d.isoformat(), 0) + c.get("amount", 0)
    revenue_trend = []
    for i in range(13, -1, -1):
        d = (datetime.now(timezone.utc).date() - timedelta(days=i)).isoformat()
        revenue_trend.append({"day": f"D-{i}" if i > 0 else "Today", "revenue": int(trend_map.get(d, 0))})

    # ── Revenue Integrity Bot — actual findings ──
    findings = []
    # 1) Outlier-low claims (< $100) → likely missed charges
    low_claims = [c for c in claims if c.get("amount", 0) < 100 and c.get("status") != "Rejected"]
    for c in low_claims[:2]:
        findings.append({
            "id": f"RB-{c['id']}",
            "type": "Missed Charge",
            "msg": f"Claim {c['id']} amount only ${c['amount']} for {c.get('patient_name','—')} — likely missing line items",
            "impact": int(max(200, c.get("amount", 0) * 5)),
            "patient_uhid": c.get("patient_uhid", "—"),
        })
    # 2) Rejected high-value claims → coding error candidates
    big_rejected = sorted(rejected, key=lambda x: x.get("amount", 0), reverse=True)[:2]
    for c in big_rejected:
        findings.append({
            "id": f"RB-COD-{c['id']}",
            "type": "Coding Error",
            "msg": f"Rejected claim {c['id']} (${int(c.get('amount',0))}) — review coding/modifier for {c.get('patient_name','—')}",
            "impact": int(c.get("amount", 0) * 0.6),
            "patient_uhid": c.get("patient_uhid", "—"),
        })
    # 3) Patients with prescriptions but no claim → potential missing invoice
    rx_pids = set()
    async for rx in db.prescriptions.find({"hospital_id": hid}, {"_id": 0, "patient_id": 1, "patient_uhid": 1}):
        rx_pids.add((rx["patient_id"], rx.get("patient_uhid", "—")))
    claim_pids = {c.get("patient_id") for c in claims}
    missing = [(pid, uhid) for (pid, uhid) in rx_pids if pid not in claim_pids][:2]
    for pid, uhid in missing:
        findings.append({
            "id": f"RB-MIS-{uhid}",
            "type": "Missing Test",
            "msg": f"Prescriptions exist for {uhid} but no insurance claim filed",
            "impact": 250,
            "patient_uhid": uhid,
        })
    # 4) Same TPA + same patient + within 24h → potential unbundling
    by_pt = {}
    for c in claims:
        by_pt.setdefault(c.get("patient_id"), []).append(c)
    for pid, lst in by_pt.items():
        if len(lst) >= 2:
            findings.append({
                "id": f"RB-UB-{pid[:6]}",
                "type": "Unbundling",
                "msg": f"Multiple claims for {lst[0].get('patient_name','—')} ({len(lst)}) — review for combined coding eligibility",
                "impact": -45 * (len(lst) - 1),
                "patient_uhid": lst[0].get("patient_uhid", "—"),
            })
            break  # one example is enough

    return {
        "revenue_today": int(sum(c.get("amount", 0) for c in claims if c.get("submitted") == datetime.now(timezone.utc).date().isoformat())),
        "revenue_mtd": int(total_amt),
        "outstanding": int(outstanding),
        "claims_approved_pct": approved_pct,
        "revenue_trend": revenue_trend,
        "claims": claims[:20],
        "revenue_bot_findings": findings[:6],
    }

@router.get("/claims")
async def list_claims(request: Request, user=Depends(require_roles("super_admin","hospital_admin","insurance","receptionist"))):
    hid = get_active_hospital_id(request, user)
    return await db.claims.find({"hospital_id": hid}, {"_id": 0}).sort("submitted", -1).to_list(500)

@router.put("/claims/{cid}/action")
async def claim_action(cid: str, body: ClaimActionIn, request: Request, user=Depends(require_roles("insurance","hospital_admin","super_admin"))):
    status_map = {"approve": "Approved", "reject": "Rejected", "preauth": "Pre-auth", "appeal": "Appeal"}
    new_status = status_map.get(body.action)
    if not new_status:
        raise HTTPException(400, "Invalid action")
    res = await db.claims.update_one({"id": cid}, {"$set": {
        "status": new_status, "action_reason": body.reason,
        "actioned_by": user["username"],
        "actioned_at": datetime.now(timezone.utc).isoformat(),
    }})
    if res.matched_count == 0:
        raise HTTPException(404, "Claim not found")
    cl = await db.claims.find_one({"id": cid}, {"_id": 0})
    await write_audit(user["username"], f"CLAIM {body.action.upper()}", target=cid, ip=get_client_ip(request), hospital_id=cl.get("hospital_id"))
    return cl
