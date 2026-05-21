"""Pharmacy + Rx Queue (FEFO dispense)."""
import uuid
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, Request

from core import db, get_current_user, get_active_hospital_id, require_roles, write_audit, get_client_ip
from models import PharmacyItemIn, DispenseIn, DispenseRxIn

router = APIRouter()

@router.get("/pharmacy/items")
async def pharmacy_items(user=Depends(get_current_user)):
    return await db.pharmacy.find({}, {"_id": 0}).to_list(500)

@router.post("/pharmacy/items")
async def add_item(body: PharmacyItemIn, user=Depends(require_roles("pharmacist","hospital_admin","super_admin"))):
    doc = body.model_dump()
    doc["id"] = str(uuid.uuid4())
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.pharmacy.insert_one(doc)
    doc.pop("_id", None)
    return doc

@router.post("/pharmacy/dispense")
async def dispense(body: DispenseIn, request: Request, user=Depends(require_roles("pharmacist","hospital_admin","super_admin"))):
    item = await db.pharmacy.find_one({"id": body.item_id}, {"_id": 0})
    if not item:
        raise HTTPException(404, "Item not found")
    if item["stock"] < body.quantity:
        raise HTTPException(400, "Insufficient stock")
    await db.pharmacy.update_one({"id": body.item_id}, {"$inc": {"stock": -body.quantity}})
    await db.dispense_logs.insert_one({
        "id": str(uuid.uuid4()), "item_id": body.item_id, "item_name": item["name"],
        "quantity": body.quantity, "patient_id": body.patient_id,
        "dispensed_by": user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    await write_audit(user["username"], "DISPENSE", target=f"{body.quantity}x {item['name']}", ip=get_client_ip(request))
    return {"ok": True, "remaining_stock": item["stock"] - body.quantity}

@router.get("/pharmacy/kpis")
async def pharmacy_kpis(user=Depends(get_current_user)):
    """Real KPIs computed from inventory + 30-day dispense velocity (predictive stock-out days)."""
    items = await db.pharmacy.find({}, {"_id": 0}).to_list(500)
    total_skus = len(items)
    low_stock = sum(1 for i in items if i["stock"] <= i["reorder_level"])
    near_expiry = sum(1 for i in items if (datetime.fromisoformat(i["expiry_date"]).date() - datetime.now(timezone.utc).date()).days <= 60)
    total_value = round(sum(i["stock"] * i["unit_price"] for i in items), 2)
    # Pull 30-day dispense logs to compute velocity per item
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    pipeline = [
        {"$match": {"created_at": {"$gte": cutoff}}},
        {"$group": {"_id": "$item_id", "qty": {"$sum": "$quantity"}}},
    ]
    velocity = {row["_id"]: row["qty"] for row in await db.dispense_logs.aggregate(pipeline).to_list(500)}
    procurement_alerts = []
    for i in items:
        v_per_day = max(velocity.get(i["id"], 0) / 30.0, 0.5)  # floor 0.5/day so we don't divide by 0
        days_left = max(1, int(i["stock"] / v_per_day))
        if i["stock"] <= i["reorder_level"] or days_left <= 14:
            procurement_alerts.append({
                "item": i["name"], "current_stock": i["stock"],
                "reorder_level": i["reorder_level"],
                "predicted_stockout_days": days_left,
                "velocity_per_day": round(v_per_day, 2),
                "supplier": i["supplier"],
                "severity": "critical" if days_left <= 5 else "warning",
            })
    procurement_alerts.sort(key=lambda x: x["predicted_stockout_days"])
    return {
        "total_skus": total_skus, "low_stock": low_stock, "near_expiry": near_expiry,
        "total_value": total_value,
        "procurement_alerts": procurement_alerts[:8],
    }

# ───────── Pending Rx Queue ─────────
@router.get("/rx-queue")
async def rx_queue(request: Request, user=Depends(get_current_user)):
    hid = get_active_hospital_id(request, user)
    return await db.prescriptions.find({"hospital_id": hid, "dispensed": {"$ne": True}}, {"_id": 0}).sort("date", -1).to_list(200)

@router.post("/rx-queue/dispense")
async def dispense_rx(body: DispenseRxIn, request: Request, user=Depends(require_roles("pharmacist","hospital_admin","super_admin"))):
    rx = await db.prescriptions.find_one({"id": body.prescription_id}, {"_id": 0})
    if not rx:
        raise HTTPException(404, "Prescription not found")
    if rx.get("dispensed"):
        raise HTTPException(400, "Already dispensed")
    drug_token = rx["drug"].split()[0].lower()
    items = await db.pharmacy.find({}, {"_id": 0}).to_list(500)
    matched = [i for i in items if drug_token in i["name"].lower()]
    matched.sort(key=lambda x: x["expiry_date"])
    if not matched:
        raise HTTPException(400, f"No stock for {rx['drug']}")
    item = matched[0]
    if item["stock"] < body.quantity:
        raise HTTPException(400, "Insufficient stock")
    if body.barcode_scanned:
        if body.barcode_scanned.strip() != item["sku"]:
            raise HTTPException(400, f"Barcode mismatch — expected {item['sku']}")
    await db.pharmacy.update_one({"id": item["id"]}, {"$inc": {"stock": -body.quantity}})
    await db.prescriptions.update_one({"id": rx["id"]}, {"$set": {
        "dispensed": True, "dispensed_by": user["username"],
        "dispensed_at": datetime.now(timezone.utc).isoformat(),
        "dispensed_item_sku": item["sku"],
    }})
    await db.dispense_logs.insert_one({
        "id": str(uuid.uuid4()), "item_id": item["id"], "item_name": item["name"],
        "quantity": body.quantity, "patient_id": rx.get("patient_id"),
        "prescription_id": rx["id"],
        "dispensed_by": user["username"],
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    await write_audit(user["username"], "DISPENSE Rx", target=f"{rx['patient_uhid']} {rx['drug']}", ip=get_client_ip(request), hospital_id=rx.get("hospital_id"))
    return {"ok": True, "drug": rx["drug"], "item_used": item["name"], "batch": item["batch_no"], "expiry": item["expiry_date"], "remaining_stock": item["stock"] - body.quantity}
