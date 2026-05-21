"""PDF discharge summary export."""
from io import BytesIO
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak

from core import db, get_current_user, require_roles, write_audit, get_client_ip

router = APIRouter()

@router.get("/patients/{pid}/discharge-summary.pdf")
async def discharge_summary_pdf(pid: str, request: Request, user=Depends(require_roles("doctor","nurse","hospital_admin","super_admin","patient","receptionist"))):
    """Generate a HIPAA-style discharge summary PDF for the patient.
    Patient role can only access their own record."""
    if user.get("role") == "patient" and user.get("linked_patient_id") != pid:
        raise HTTPException(403, "Forbidden")
    p = await db.patients.find_one({"id": pid}, {"_id": 0})
    if not p:
        raise HTTPException(404, "Patient not found")
    visits = await db.opd_visits.find({"patient_id": pid}, {"_id": 0}).sort("created_at", -1).to_list(20)
    prescriptions = await db.prescriptions.find({"patient_id": pid}, {"_id": 0}).sort("date", -1).to_list(50)
    lab = await db.lab_results.find({"patient_uhid": p["uhid"]}, {"_id": 0}).sort("ordered_at", -1).to_list(20)
    vitals = await db.vitals.find({"patient_id": pid}, {"_id": 0}).sort("ts", -1).to_list(5)
    hosp = await db.hospitals.find_one({"id": p.get("hospital_id")}, {"_id": 0}) or {"name": "Meridian HMS", "city": "—"}

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.6*inch, rightMargin=0.6*inch, topMargin=0.5*inch, bottomMargin=0.5*inch)
    styles = getSampleStyleSheet()
    h_title = ParagraphStyle("h_title", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#0f766e"), spaceAfter=4)
    h_sub = ParagraphStyle("h_sub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0f172a"), spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#1e293b"), leading=13)
    footer = ParagraphStyle("footer", parent=styles["Normal"], fontSize=7.5, textColor=colors.HexColor("#94a3b8"))

    story = []
    story.append(Paragraph(f"<b>{hosp.get('name','—')}</b>", h_title))
    story.append(Paragraph(f"{hosp.get('city','—')} · Discharge Summary · Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", h_sub))

    # Patient Info table
    info = [
        ["Patient Name", p.get("name","—"), "UHID", p.get("uhid","—")],
        ["Age / Gender", f"{p.get('age','—')} / {p.get('gender','—')}", "Blood Group", p.get("blood_group","—")],
        ["Phone", p.get("phone","—"), "Department", p.get("department","—")],
        ["Insurance", p.get("insurance_provider","—"), "Status", p.get("status","—")],
        ["Allergies", p.get("allergies","None"), "Hospital", p.get("hospital_id","—")],
    ]
    t = Table(info, colWidths=[1.0*inch, 2.4*inch, 1.0*inch, 2.4*inch])
    t.setStyle(TableStyle([
        ("FONTNAME", (0,0), (-1,-1), "Helvetica"),
        ("FONTSIZE", (0,0), (-1,-1), 9),
        ("TEXTCOLOR", (0,0), (0,-1), colors.HexColor("#64748b")),
        ("TEXTCOLOR", (2,0), (2,-1), colors.HexColor("#64748b")),
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#f1f5f9")),
        ("BACKGROUND", (2,0), (2,-1), colors.HexColor("#f1f5f9")),
        ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0,0), (-1,-1), 6), ("RIGHTPADDING", (0,0), (-1,-1), 6),
        ("TOPPADDING", (0,0), (-1,-1), 5), ("BOTTOMPADDING", (0,0), (-1,-1), 5),
    ]))
    story.append(t)

    # Recent Vitals
    if vitals:
        story.append(Paragraph("Recent Vitals", h2))
        rows = [["Recorded At", "BP", "HR", "Temp", "SpO₂", "RR"]]
        for v in vitals:
            rows.append([
                v["ts"][:16].replace("T"," "),
                f"{v.get('bp_sys','—')}/{v.get('bp_dia','—')}",
                str(v.get("hr","—")), f"{v.get('temp','—')}°F",
                f"{v.get('spo2','—')}%", str(v.get("rr","—")),
            ])
        vt = Table(rows, colWidths=[1.5*inch]+[0.9*inch]*5)
        vt.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#0f766e")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTSIZE", (0,0), (-1,-1), 8.5),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
            ("LEFTPADDING", (0,0), (-1,-1), 5), ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ]))
        story.append(vt)

    # Visits + SOAP
    if visits:
        story.append(Paragraph("Clinical Visits & SOAP Notes", h2))
        for v in visits[:5]:
            story.append(Paragraph(f"<b>{v.get('created_at','—')[:10]}</b> · {v.get('chief_complaint','—')} · <i>{v.get('status','—')}</i>", body))
            for k, lbl in [("soap_subjective","S"),("soap_objective","O"),("soap_assessment","A"),("soap_plan","P")]:
                txt = v.get(k) or "—"
                if txt and txt != "—":
                    story.append(Paragraph(f"<b>{lbl}:</b> {txt[:400]}", body))
            story.append(Spacer(1, 6))

    # Prescriptions
    if prescriptions:
        story.append(Paragraph("Discharge Medications", h2))
        rows = [["Drug", "Dose", "Frequency", "Duration", "Prescribed By", "Date"]]
        for rx in prescriptions[:15]:
            rows.append([
                rx.get("drug","—"), rx.get("dose","—"), rx.get("frequency","—"),
                f"{rx.get('duration_days','—')} days",
                rx.get("prescribed_by","—"), rx.get("date","—"),
            ])
        rt = Table(rows, colWidths=[1.6*inch, 0.8*inch, 1.1*inch, 0.9*inch, 1.4*inch, 0.9*inch])
        rt.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#0369a1")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTSIZE", (0,0), (-1,-1), 8.5),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
            ("LEFTPADDING", (0,0), (-1,-1), 5), ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ]))
        story.append(rt)

    # Lab investigations
    if lab:
        story.append(Paragraph("Lab Investigations", h2))
        rows = [["Order ID", "Test", "Status", "AI Triage", "Urgency", "Impression"]]
        for l in lab[:10]:
            rows.append([
                l.get("order_id","—"), l.get("test","—"), l.get("status","—"),
                l.get("ai_triage","—"), l.get("urgency","—").upper(),
                (l.get("impression","") or "—")[:50],
            ])
        lt = Table(rows, colWidths=[0.8*inch, 1.0*inch, 0.9*inch, 1.2*inch, 0.7*inch, 2.1*inch])
        lt.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#7c3aed")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTSIZE", (0,0), (-1,-1), 8.5),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
            ("LEFTPADDING", (0,0), (-1,-1), 5), ("RIGHTPADDING", (0,0), (-1,-1), 5),
        ]))
        story.append(lt)

    story.append(Spacer(1, 16))
    story.append(Paragraph(
        "This document is generated by Meridian HMS — a HIPAA / GDPR / DPDP-compliant system. "
        f"Generated by user: <b>{user.get('username','—')}</b>. "
        "Not for forwarding without patient consent.",
        footer
    ))

    doc.build(story)
    pdf = buf.getvalue()
    buf.close()
    await write_audit(user["username"], "EXPORT discharge-summary", target=p["uhid"], ip=get_client_ip(request), hospital_id=p.get("hospital_id"))
    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="discharge-{p["uhid"]}.pdf"'
    })
