"""Compliance Officer attestation PDF — single-page chain integrity report.

Bundles a non-tamperable summary of the audit chain state at a moment in time:
  • Latest sequence + total events
  • Latest Merkle checkpoint hash
  • Chain verification result (ok / broken_at)
  • Number of checkpoints
  • Officer attestation (signed_by + IP + timestamp)
"""
from io import BytesIO
import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from core import db, require_roles, write_audit, get_client_ip, CHECKPOINT_INTERVAL

router = APIRouter()

@router.get("/compliance/attestation.pdf")
async def attestation_pdf(request: Request, user=Depends(require_roles("compliance_officer","super_admin","hospital_admin"))):
    """Generate and return a single-page HIPAA §164.312 audit-chain attestation PDF."""
    # Walk chain (reuse logic from admin.verify_audit_chain — small enough to inline)
    cp_prev = "0" * 64
    cp_count = 0
    last_block_end = 0
    chain_ok = True
    broken_at = None
    async for cp in db.audit_checkpoints.find({}, {"_id": 0}).sort("block_end", 1):
        cp_count += 1
        expected = hashlib.sha256(f"{cp['block_start']}|{cp['block_end']}|{cp['merkle_root']}|{cp_prev}".encode()).hexdigest()
        if expected != cp["checkpoint_hash"]:
            chain_ok = False
            broken_at = cp["id"]
            break
        cp_prev = cp["checkpoint_hash"]
        last_block_end = cp["block_end"]

    tail_count = 0
    if chain_ok:
        last_row = await db.audit_log.find_one({"seq": last_block_end}, {"_id": 0, "hash": 1}) if last_block_end else None
        prev = (last_row or {}).get("hash", "0" * 64)
        async for r in db.audit_log.find({"seq": {"$gt": last_block_end}}, {"_id": 0}).sort("seq", 1):
            tail_count += 1
            payload = f"{r['seq']}|{r['actor']}|{r['action']}|{r.get('target','')}|{r['ts']}|{prev}"
            h = hashlib.sha256(payload.encode()).hexdigest()
            if h != r["hash"]:
                chain_ok = False
                broken_at = f"row-{r['seq']}"
                break
            prev = r["hash"]

    total = await db.audit_log.count_documents({})
    last_cp = await db.audit_checkpoints.find_one({}, {"_id": 0}, sort=[("block_end", -1)])
    last_row = await db.audit_log.find_one({}, {"_id": 0}, sort=[("seq", -1)])
    hospitals = await db.hospitals.count_documents({})

    # Build PDF
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=LETTER, leftMargin=0.6*inch, rightMargin=0.6*inch, topMargin=0.5*inch, bottomMargin=0.5*inch)
    styles = getSampleStyleSheet()
    h_title = ParagraphStyle("h_title", parent=styles["Heading1"], fontSize=20, textColor=colors.HexColor("#0f766e"), spaceAfter=4)
    h_sub = ParagraphStyle("h_sub", parent=styles["Normal"], fontSize=9, textColor=colors.HexColor("#475569"), spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, textColor=colors.HexColor("#0f172a"), spaceBefore=10, spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["Normal"], fontSize=9.5, textColor=colors.HexColor("#1e293b"), leading=13)
    big = ParagraphStyle("big", parent=styles["Normal"], fontSize=14, textColor=colors.HexColor("#0f172a"), leading=18, spaceBefore=4)
    footer = ParagraphStyle("footer", parent=styles["Normal"], fontSize=7.5, textColor=colors.HexColor("#94a3b8"))
    mono = ParagraphStyle("mono", parent=styles["Normal"], fontName="Courier", fontSize=8, textColor=colors.HexColor("#1e293b"))

    story = []
    story.append(Paragraph("<b>Audit Chain Attestation</b>", h_title))
    story.append(Paragraph("Meridian Hospital Management System · HIPAA §164.312(b) · ISO/IEC 27001 A.12.4", h_sub))

    # Status banner
    status_color = colors.HexColor("#059669") if chain_ok else colors.HexColor("#dc2626")
    status_text = "VERIFIED — Chain integrity intact" if chain_ok else f"BROKEN — Chain compromised at {broken_at}"
    banner = Table([[Paragraph(f'<font color="white"><b>{status_text}</b></font>', big)]], colWidths=[7.0*inch])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,-1), status_color),
        ("LEFTPADDING", (0,0), (-1,-1), 14), ("RIGHTPADDING", (0,0), (-1,-1), 14),
        ("TOPPADDING", (0,0), (-1,-1), 12), ("BOTTOMPADDING", (0,0), (-1,-1), 12),
    ]))
    story.append(banner)

    # Summary table
    story.append(Paragraph("Chain Summary", h2))
    last_seq = (last_row or {}).get("seq", 0)
    last_hash = (last_row or {}).get("hash", "—")
    last_cp_id = (last_cp or {}).get("id", "—")
    last_cp_root = (last_cp or {}).get("merkle_root", "—")
    summary = [
        ["Total audit events",     str(total)],
        ["Latest sequence",        f"#{last_seq:06d}"],
        ["Latest row hash",        last_hash[:32] + "…" if len(last_hash) > 32 else last_hash],
        ["Total checkpoints",      str(cp_count)],
        ["Checkpoint interval",    f"every {CHECKPOINT_INTERVAL} events"],
        ["Latest checkpoint id",   last_cp_id],
        ["Latest Merkle root",     last_cp_root[:32] + "…" if len(last_cp_root) > 32 else last_cp_root],
        ["Tail rows verified",     str(tail_count)],
        ["Hospitals tracked",      str(hospitals)],
    ]
    t = Table(summary, colWidths=[2.0*inch, 5.0*inch])
    t.setStyle(TableStyle([
        ("FONTSIZE", (0,0), (-1,-1), 9.5),
        ("FONTNAME", (1,0), (1,-1), "Courier"),
        ("TEXTCOLOR", (0,0), (0,-1), colors.HexColor("#475569")),
        ("BACKGROUND", (0,0), (0,-1), colors.HexColor("#f1f5f9")),
        ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
        ("LEFTPADDING", (0,0), (-1,-1), 8), ("RIGHTPADDING", (0,0), (-1,-1), 8),
        ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6),
    ]))
    story.append(t)

    # Checkpoint chain (last 8)
    if cp_count > 0:
        story.append(Paragraph("Recent Merkle Checkpoint Chain", h2))
        rows = [["#", "Block Range", "Checkpoint Hash (truncated)", "Timestamp"]]
        last_cps = await db.audit_checkpoints.find({}, {"_id": 0}).sort("block_end", -1).to_list(8)
        for cp in last_cps:
            rows.append([
                cp["id"],
                f"{cp['block_start']}–{cp['block_end']}",
                cp["checkpoint_hash"][:24] + "…",
                cp["ts"][:19].replace("T", " "),
            ])
        ct = Table(rows, colWidths=[1.0*inch, 1.2*inch, 3.0*inch, 1.8*inch])
        ct.setStyle(TableStyle([
            ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#0f172a")),
            ("TEXTCOLOR", (0,0), (-1,0), colors.white),
            ("FONTSIZE", (0,0), (-1,-1), 8),
            ("FONTNAME", (0,1), (-1,-1), "Courier"),
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("LINEBELOW", (0,0), (-1,-1), 0.25, colors.HexColor("#e2e8f0")),
            ("LEFTPADDING", (0,0), (-1,-1), 6), ("RIGHTPADDING", (0,0), (-1,-1), 6),
            ("TOPPADDING", (0,0), (-1,-1), 4), ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ]))
        story.append(ct)

    # Officer attestation block
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ip = get_client_ip(request)
    story.append(Paragraph("Officer Attestation", h2))
    att_text = (
        f"<b>I, {user.get('name', user['username'])}</b> ({user['role'].replace('_',' ')}), "
        f"having accessed this system from <b>{ip}</b> at <b>{now_iso}</b>, "
        f"hereby certify that the audit-chain integrity verification was performed "
        f"and the result is "
        f"<b><font color='{'#059669' if chain_ok else '#dc2626'}'>"
        f"{'INTACT' if chain_ok else 'COMPROMISED'}</font></b>. "
        f"This attestation is produced by Meridian HMS in compliance with "
        f"<b>HIPAA §164.312(b)</b> Audit Controls and <b>ISO/IEC 27001 Annex A.12.4</b> "
        f"Logging and Monitoring requirements."
    )
    story.append(Paragraph(att_text, body))

    # Doc fingerprint (hash of summary content for non-repudiation)
    fingerprint = hashlib.sha256(
        f"{total}|{last_seq}|{last_hash}|{cp_count}|{last_cp_id}|{last_cp_root}|{chain_ok}|{user['username']}|{now_iso}".encode()
    ).hexdigest()
    story.append(Spacer(1, 8))
    story.append(Paragraph(f"<b>Document fingerprint (SHA-256):</b>", body))
    story.append(Paragraph(fingerprint, mono))

    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "This attestation document was system-generated. "
        "Any modification will invalidate the document fingerprint above. "
        "Verify by recomputing SHA-256 over the listed inputs.",
        footer
    ))

    doc.build(story)
    pdf = buf.getvalue()
    buf.close()

    await write_audit(user["username"], "ATTEST audit-chain", target=f"chain-ok={chain_ok}", ip=ip, meta={"total": total, "chain_ok": chain_ok, "fingerprint": fingerprint})

    return Response(content=pdf, media_type="application/pdf", headers={
        "Content-Disposition": f'inline; filename="attestation-{datetime.now(timezone.utc).date()}.pdf"',
        "X-Document-Fingerprint": fingerprint,
        "X-Chain-Ok": "true" if chain_ok else "false",
    })
