"""Database seeding — idempotent, runs on every startup."""
import uuid
import random
from datetime import datetime, timezone, timedelta

from core import db, hash_password, verify_password, HOSPITAL_IDS

SEED_USERS = [
    {"username": "superadmin", "password": "SuperAdmin@123", "role": "super_admin",   "name": "Sarah Mitchell", "email": "superadmin@hms.com",  "hospital_id": "h-meridian-bgl"},
    {"username": "admin",       "password": "Admin@123",      "role": "hospital_admin","name": "James Carter",   "email": "admin@hms.com",       "hospital_id": "h-meridian-bgl"},
    {"username": "doctor",      "password": "Doctor@123",     "role": "doctor",        "name": "Dr. Priya Sharma","email": "doctor@hms.com",      "hospital_id": "h-meridian-bgl"},
    {"username": "nurse",       "password": "Nurse@123",      "role": "nurse",         "name": "Emily Johnson",  "email": "nurse@hms.com",       "hospital_id": "h-meridian-bgl"},
    {"username": "patient",     "password": "Patient@123",    "role": "patient",       "name": "Michael Brown",  "email": "patient@hms.com",     "hospital_id": "h-meridian-bgl"},
    {"username": "receptionist","password": "Reception@123",  "role": "receptionist",  "name": "Anita Verma",    "email": "reception@hms.com",   "hospital_id": "h-meridian-bgl"},
    {"username": "pharmacist",  "password": "Pharma@123",     "role": "pharmacist",    "name": "Robert Liu",     "email": "pharmacist@hms.com",  "hospital_id": "h-meridian-bgl"},
    {"username": "insurance",   "password": "Insurance@123",  "role": "insurance",     "name": "David Wilson",   "email": "insurance@hms.com",   "hospital_id": "h-meridian-bgl"},
    {"username": "labtech",     "password": "Lab@123",        "role": "lab_tech",      "name": "Sophia Patel",   "email": "labtech@hms.com",     "hospital_id": "h-meridian-bgl"},
    {"username": "compliance",  "password": "Compliance@123", "role": "compliance_officer","name": "Maya Iyer",   "email": "compliance@hms.com",  "hospital_id": "h-meridian-bgl"},
]

async def seed_users():
    for u in SEED_USERS:
        existing = await db.users.find_one({"username": u["username"]})
        if not existing:
            await db.users.insert_one({
                "id": str(uuid.uuid4()),
                "username": u["username"],
                "password_hash": hash_password(u["password"]),
                "role": u["role"],
                "name": u["name"],
                "email": u["email"],
                "hospital_id": u["hospital_id"],
                "created_at": datetime.now(timezone.utc).isoformat(),
            })
        else:
            updates = {}
            if not verify_password(u["password"], existing["password_hash"]):
                updates["password_hash"] = hash_password(u["password"])
            if not existing.get("hospital_id"):
                updates["hospital_id"] = u["hospital_id"]
            if updates:
                await db.users.update_one({"username": u["username"]}, {"$set": updates})

async def link_patient_user():
    pu = await db.users.find_one({"username": "patient"}, {"_id": 0})
    if not pu:
        return
    if pu.get("linked_patient_id"):
        return
    first = await db.patients.find_one({"hospital_id": pu.get("hospital_id", "h-meridian-bgl")}, {"_id": 0}, sort=[("created_at", 1)])
    if first:
        await db.users.update_one({"username": "patient"}, {"$set": {"linked_patient_id": first["id"]}})

async def seed_patients():
    if await db.patients.count_documents({}) > 0:
        return
    departments = ["Cardiology", "Neurology", "Orthopedics", "Pediatrics", "Oncology", "General Medicine", "Emergency"]
    insurances = ["Aetna", "BlueCross", "UnitedHealth", "Cigna", "Humana", "Self-Pay", "Star Health", "HDFC Ergo"]
    statuses = ["Active", "Admitted", "Discharged", "OPD"]
    blood_groups = ["O+", "A+", "B+", "AB+", "O-", "A-"]
    first = ["Aiden", "Olivia", "Noah", "Emma", "Liam", "Ava", "Ethan", "Sophia", "Mason", "Isabella", "Lucas", "Mia", "Arjun", "Priya", "Rohan", "Anika", "Vikram", "Neha"]
    last = ["Smith", "Johnson", "Brown", "Patel", "Sharma", "Williams", "Davis", "Miller", "Wilson", "Moore", "Taylor", "Anderson", "Reddy", "Singh", "Khan"]
    docs = []
    for i in range(48):
        docs.append({
            "id": str(uuid.uuid4()),
            "uhid": f"UH{2026000 + i}",
            "name": f"{random.choice(first)} {random.choice(last)}",
            "age": random.randint(2, 85),
            "gender": random.choice(["Male", "Female"]),
            "phone": f"+1-555-{random.randint(1000,9999)}",
            "department": random.choice(departments),
            "insurance_provider": random.choice(insurances),
            "status": random.choice(statuses),
            "blood_group": random.choice(blood_groups),
            "allergies": random.choice(["None", "Penicillin", "Pollen", "Latex", "None", "None"]),
            "hospital_id": HOSPITAL_IDS[i % len(HOSPITAL_IDS)],
            "created_at": (datetime.now(timezone.utc) - timedelta(days=random.randint(0, 90))).isoformat(),
        })
    await db.patients.insert_many(docs)

async def seed_pharmacy():
    if await db.pharmacy.count_documents({}) > 0:
        return
    items = [
        ("Paracetamol 500mg", "PCM500", "Analgesic", 1200, 200, 0.20, 30, 280),
        ("Amoxicillin 250mg", "AMX250", "Antibiotic", 80, 150, 0.45, 60, 90),
        ("Ibuprofen 400mg", "IBP400", "Analgesic", 540, 100, 0.30, 90, 320),
        ("Insulin Glargine", "INSGL", "Diabetic", 35, 50, 18.00, 120, 75),
        ("Metformin 500mg", "MET500", "Diabetic", 920, 200, 0.15, 200, 540),
        ("Atorvastatin 20mg", "ATR20", "Cardiac", 410, 100, 0.60, 150, 280),
        ("Salbutamol Inhaler", "SBL100", "Respiratory", 22, 40, 4.50, 45, 50),
        ("Omeprazole 20mg", "OMP20", "Gastric", 670, 150, 0.25, 75, 380),
        ("Aspirin 75mg", "ASP75", "Cardiac", 1500, 200, 0.10, 365, 800),
        ("Cefixime 200mg", "CFX200", "Antibiotic", 140, 100, 0.85, 30, 150),
        ("Saline 0.9% IV", "SAL09", "IV Fluid", 230, 80, 1.20, 120, 240),
        ("Heparin 5000IU", "HEP5K", "Anticoagulant", 65, 40, 8.00, 90, 80),
        ("Adrenaline 1mg", "ADR1", "Emergency", 28, 20, 6.50, 60, 45),
        ("Diazepam 5mg", "DZP5", "Sedative", 180, 50, 0.55, 180, 200),
        ("Ondansetron 4mg", "OND4", "Antiemetic", 95, 60, 1.10, 60, 110),
    ]
    suppliers = ["MedSupply Inc", "PharmaCorp", "Apollo Distributors", "Cipla Direct"]
    docs = []
    for n, sku, cat, stock, reorder, price, days, batch in items:
        docs.append({
            "id": str(uuid.uuid4()),
            "name": n, "sku": sku, "category": cat, "stock": stock,
            "reorder_level": reorder, "unit_price": price,
            "expiry_date": (datetime.now(timezone.utc) + timedelta(days=days)).date().isoformat(),
            "batch_no": f"BCH-{batch}",
            "supplier": random.choice(suppliers),
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    await db.pharmacy.insert_many(docs)

async def seed_opd():
    if await db.opd_visits.count_documents({}) > 0:
        return
    patients = await db.patients.find({}, {"_id": 0}).limit(8).to_list(8)
    complaints = [
        "Persistent cough with fever for 3 days",
        "Chest pain on exertion, mild SOB",
        "Severe headache with photophobia",
        "Lower back pain radiating to left leg",
        "Abdominal pain in right lower quadrant",
        "Recurrent dizziness and palpitations",
    ]
    docs = []
    for i, p in enumerate(patients):
        docs.append({
            "id": str(uuid.uuid4()),
            "patient_id": p["id"],
            "patient_name": p["name"],
            "patient_uhid": p["uhid"],
            "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
            "chief_complaint": random.choice(complaints),
            "vitals": {
                "bp": f"{random.randint(110,140)}/{random.randint(70,90)}",
                "hr": random.randint(65, 110),
                "temp": round(random.uniform(97.5, 101.5), 1),
                "spo2": random.randint(94, 99),
                "rr": random.randint(14, 22),
            },
            "soap_subjective": "", "soap_objective": "", "soap_assessment": "", "soap_plan": "",
            "status": "Waiting" if i > 2 else random.choice(["In Consult", "Waiting", "Vitals Done"]),
            "queue_no": i + 1,
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    await db.opd_visits.insert_many(docs)

async def seed_lab_results():
    if await db.lab_results.count_documents({}) > 0:
        return
    rng = random.Random(11)
    triage_flags = ["Brain Hemorrhage", "Consolidation", "Mass Lesion", "Pleural Effusion", "Normal", "Normal", "Normal"]
    tests = ["CBC", "LFT", "KFT", "Lipid Profile", "CT Brain", "Chest X-Ray", "MRI Spine", "USG Abdomen"]
    names = ["Olivia Smith", "Liam Brown", "Mia Davis", "Ethan Patel", "Anika Singh", "Noah Reddy"]
    docs = []
    for i in range(20):
        flag = rng.choice(triage_flags)
        urgency = "high" if flag in ("Brain Hemorrhage", "Mass Lesion") else "medium" if flag in ("Consolidation", "Pleural Effusion") else "low"
        docs.append({
            "id": str(uuid.uuid4()),
            "order_id": f"LAB-{8000 + i}",
            "patient_uhid": f"UH{2026000 + rng.randint(0, 47)}",
            "patient_name": rng.choice(names),
            "test": rng.choice(tests),
            "ai_triage": flag,
            "urgency": urgency,
            "status": rng.choice(["Pending", "In Progress", "Awaiting Review"]),
            "ordered_at": (datetime.now(timezone.utc) - timedelta(minutes=rng.randint(10, 720))).isoformat(),
            "hospital_id": HOSPITAL_IDS[i % len(HOSPITAL_IDS)],
        })
    await db.lab_results.insert_many(docs)

async def migrate_hospital_ids():
    no_hosp = await db.patients.find({"hospital_id": {"$exists": False}}, {"_id": 0, "id": 1}).to_list(1000)
    for i, p in enumerate(no_hosp):
        await db.patients.update_one({"id": p["id"]}, {"$set": {"hospital_id": HOSPITAL_IDS[i % len(HOSPITAL_IDS)]}})
    visits = await db.opd_visits.find({"hospital_id": {"$exists": False}}, {"_id": 0}).to_list(1000)
    for v in visits:
        p = await db.patients.find_one({"id": v["patient_id"]}, {"_id": 0, "hospital_id": 1})
        await db.opd_visits.update_one({"id": v["id"]}, {"$set": {"hospital_id": (p or {}).get("hospital_id", "h-meridian-bgl")}})
    no_h = await db.lab_results.find({"hospital_id": {"$exists": False}}, {"_id": 0, "id": 1}).to_list(1000)
    for i, l in enumerate(no_h):
        await db.lab_results.update_one({"id": l["id"]}, {"$set": {"hospital_id": HOSPITAL_IDS[i % len(HOSPITAL_IDS)]}})

async def seed_prescriptions_and_claims():
    if await db.prescriptions.count_documents({}) == 0:
        rng = random.Random(7)
        drugs = ["Paracetamol", "Amoxicillin", "Metformin", "Atorvastatin", "Omeprazole", "Aspirin", "Cefixime", "Ibuprofen"]
        doctors = ["Dr. Sharma", "Dr. Khan", "Dr. Rao", "Dr. Mehta", "Dr. Iyer"]
        rx_docs = []
        async for p in db.patients.find({}, {"_id": 0, "id": 1, "uhid": 1, "hospital_id": 1}):
            for _ in range(rng.randint(1, 4)):
                rx_docs.append({
                    "id": f"RX-{rng.randint(10000,99999)}",
                    "patient_id": p["id"], "patient_uhid": p["uhid"],
                    "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
                    "drug": rng.choice(drugs),
                    "dose": rng.choice(["250mg","500mg","1g","75mg","20mg"]),
                    "frequency": rng.choice(["1-0-1","0-0-1","1-1-1","SOS"]),
                    "duration_days": rng.randint(3, 14),
                    "prescribed_by": rng.choice(doctors),
                    "date": (datetime.now(timezone.utc) - timedelta(days=rng.randint(0,60))).date().isoformat(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                })
        if rx_docs:
            await db.prescriptions.insert_many(rx_docs)
    if await db.claims.count_documents({}) == 0:
        rng = random.Random(13)
        tpas = ["Aetna", "BlueCross", "Cigna", "Star Health", "UnitedHealth", "HDFC Ergo"]
        statuses = ["Approved", "Pending", "Pre-auth", "Rejected"]
        cl_docs = []
        async for p in db.patients.find({}, {"_id": 0, "id": 1, "uhid": 1, "name": 1, "hospital_id": 1}):
            for _ in range(rng.randint(1, 3)):
                cl_docs.append({
                    "id": f"CL-{rng.randint(9000,9999)}",
                    "patient_id": p["id"], "patient_uhid": p["uhid"], "patient_name": p["name"],
                    "hospital_id": p.get("hospital_id", "h-meridian-bgl"),
                    "tpa": rng.choice(tpas),
                    "amount": rng.randint(2000, 45000),
                    "status": rng.choice(statuses),
                    "submitted": (datetime.now(timezone.utc) - timedelta(days=rng.randint(0, 40))).date().isoformat(),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                })
        if cl_docs:
            await db.claims.insert_many(cl_docs)

async def seed_hospitals():
    if await db.hospitals.count_documents({}) > 0:
        return
    docs = [
        {"id": "h-meridian-bgl", "name": "St. Meridian General",  "city": "Bengaluru",  "beds": 320, "occupancy": 72, "doctors": 142, "code": "MERIDIAN-BGL"},
        {"id": "h-aurora-mum",   "name": "Aurora Specialty",      "city": "Mumbai",     "beds": 480, "occupancy": 81, "doctors": 198, "code": "AURORA-MUM"},
        {"id": "h-helix-del",    "name": "Helix Medicity",        "city": "New Delhi",  "beds": 260, "occupancy": 64, "doctors": 105, "code": "HELIX-DEL"},
        {"id": "h-coastline-blr","name": "Coastline Children's",  "city": "Goa",        "beds": 120, "occupancy": 58, "doctors": 48,  "code": "COASTLINE-GOA"},
    ]
    await db.hospitals.insert_many(docs)

async def seed_ot_rooms():
    """Real OT rooms in db.ot_rooms, one set per hospital."""
    if await db.ot_rooms.count_documents({}) > 0:
        return
    rng = random.Random(7)
    procedures = ["CABG", "Knee Replacement", "Appendectomy", "C-Section", "Hernia Repair", "Cholecystectomy", "Cataract", "Hysterectomy"]
    surgeons = ["Dr. Rao", "Dr. Mehta", "Dr. Khan", "Dr. Iyer", "Dr. Sharma"]
    statuses = ["In Surgery", "Scheduled", "Cleaning", "Available"]
    docs = []
    for hid in HOSPITAL_IDS:
        for i in range(1, 5):
            docs.append({
                "id": str(uuid.uuid4()),
                "ot": f"OT-{i}",
                "hospital_id": hid,
                "status": rng.choice(statuses),
                "procedure": rng.choice(procedures),
                "surgeon": rng.choice(surgeons),
                "patient_uhid": f"UH{2026000 + rng.randint(0, 47)}",
                "start_time": "08:30", "end_time": "12:00",
                "progress": rng.randint(0, 100),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
    await db.ot_rooms.insert_many(docs)

async def seed_alerts():
    """Persisted alerts feed in db.alerts_log so dashboard can read real history."""
    if await db.alerts_log.count_documents({}) > 0:
        return
    rng = random.Random(99)
    templates = [
        ("critical", "ICU-7 vitals: BP 78/52 — patient destabilizing"),
        ("warning",  "Pharmacy stock-out predicted: Salbutamol Inhaler in 4 days"),
        ("info",     "Lab result ready: Patient UH2026004 (CBC)"),
        ("warning",  "OT-1 consumables: Sutures running low (12 left)"),
        ("critical", "Diagnostic Vision: Brain hemorrhage flagged on CT-2871"),
        ("info",     "Discharge cleared: UH2026019 → Cardiology"),
        ("warning",  "Patient UH2026034: HR sustained > 120 bpm for 5 min"),
    ]
    docs = []
    for hid in HOSPITAL_IDS:
        for i, (lvl, msg) in enumerate(templates):
            docs.append({
                "id": str(uuid.uuid4()),
                "level": lvl, "msg": msg,
                "hospital_id": hid,
                "ts": (datetime.now(timezone.utc) - timedelta(minutes=rng.randint(2, 90))).isoformat(),
            })
    await db.alerts_log.insert_many(docs)
