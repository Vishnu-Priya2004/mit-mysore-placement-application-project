"""ATS-friendly resume generator.

Rules followed so Applicant Tracking Systems can parse it:
  * single column, no tables, no text boxes, no images/icons, no headers/footers
  * standard fonts (Helvetica) - fully embedded text, selectable/searchable
  * conventional section names: Summary, Education, Skills, Projects,
    Experience, Certifications, Achievements
  * plain hyphen/bullet characters, dates written as plain text
  * contact details as plain text on the first lines
"""
import io
from xml.sax.saxutils import escape

from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, KeepTogether

COLLEGE = "Maharaja Institute of Technology Mysore"
UNIVERSITY = "Visvesvaraya Technological University (VTU)"


def _lines(text):
    return [l.strip(" -\u2022*\t") for l in (text or "").splitlines() if l.strip()]


def _blocks(text):
    """Blank-line separated blocks -> [(heading, [bullets])]."""
    out, cur = [], []
    for raw in (text or "").splitlines() + [""]:
        if raw.strip():
            cur.append(raw.strip(" -\u2022*\t"))
        elif cur:
            out.append((cur[0], cur[1:]))
            cur = []
    return out


def _skills(text):
    return [s.strip() for s in (text or "").replace("\n", ",").split(",") if s.strip()]


def _contact(s):
    parts = [s.get("email"), s.get("phone"), s.get("city"), s.get("linkedin"), s.get("github")]
    return [p for p in parts if p]


def _education(s):
    rows = []
    if s.get("ug_pct") is not None:
        score = f"CGPA {s['ug_raw']:g}" if s.get("ug_scale") == "cgpa" and s.get("ug_raw") else f"{s['ug_pct']:g}%"
        yr = f", {s['year_of_passing']}" if s.get("year_of_passing") else ""
        rows.append((f"Bachelor of Engineering in {s.get('branch_name') or s.get('branch')}",
                     f"{COLLEGE}, {UNIVERSITY}{yr}", f"Aggregate: {score} ({s['ug_pct']:g}%)" if "CGPA" in score else f"Aggregate: {score}"))
    if s.get("puc_pct") is not None:
        yr = f", {s['puc_year']}" if s.get("puc_year") else ""
        rows.append(("Pre-University Course (PUC / 12th)", f"{s.get('puc_college') or ''}{yr}".strip(", "), f"Percentage: {s['puc_pct']:g}%"))
    if s.get("tenth_pct") is not None:
        yr = f", {s['tenth_year']}" if s.get("tenth_year") else ""
        rows.append(("SSLC (10th)", f"{s.get('tenth_school') or ''}{yr}".strip(", "), f"Percentage: {s['tenth_pct']:g}%"))
    return rows


def build_text(s):
    L = [s["name"].upper(), " | ".join(_contact(s)), ""]
    if s.get("summary"):
        L += ["SUMMARY", s["summary"].strip(), ""]
    L.append("EDUCATION")
    for deg, inst, score in _education(s):
        L += [deg, inst, score]
    L.append("")
    if _skills(s.get("skills")):
        L += ["SKILLS", ", ".join(_skills(s["skills"])), ""]
    for title, key in (("PROJECTS", "projects"), ("EXPERIENCE", "experience")):
        blocks = _blocks(s.get(key))
        if blocks:
            L.append(title)
            for head, bullets in blocks:
                L.append(head)
                L += [f"- {b}" for b in bullets]
            L.append("")
    for title, key in (("CERTIFICATIONS", "certifications"), ("ACHIEVEMENTS", "achievements")):
        items = _lines(s.get(key))
        if items:
            L.append(title)
            L += [f"- {i}" for i in items]
            L.append("")
    return "\n".join(L).strip() + "\n"


def build_pdf(s):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"{s['name']} - Resume", author=s["name"])
    name = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=18, leading=22, alignment=TA_CENTER)
    contact = ParagraphStyle("contact", fontName="Helvetica", fontSize=9.5, leading=13, alignment=TA_CENTER)
    h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=9, spaceAfter=1)
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13.5)
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold")

    def P(t, st=body):
        return Paragraph(escape(t), st)

    def section(title):
        return [Paragraph(title, h), HRFlowable(width="100%", thickness=0.6, color="#000000", spaceAfter=3)]

    def bullets(items):
        return ListFlowable([ListItem(P(i), leftIndent=12, bulletColor="#000000") for i in items],
                            bulletType="bullet", start="\u2022", leftIndent=12, bulletFontSize=8)

    f = [P(s["name"], name), Paragraph(escape("  |  ".join(_contact(s))), contact)]
    if s.get("summary"):
        f += section("SUMMARY") + [P(s["summary"].strip())]
    f += section("EDUCATION")
    for deg, inst, score in _education(s):
        f += [KeepTogether([P(deg, bold), P(inst), P(score), Spacer(1, 3)])]
    if _skills(s.get("skills")):
        f += section("SKILLS") + [P(", ".join(_skills(s["skills"])))]
    for title, key in (("PROJECTS", "projects"), ("EXPERIENCE", "experience")):
        blocks = _blocks(s.get(key))
        if blocks:
            f += section(title)
            for head, bl in blocks:
                items = [P(head, bold)] + ([bullets(bl)] if bl else []) + [Spacer(1, 3)]
                f.append(KeepTogether(items))
    for title, key in (("CERTIFICATIONS", "certifications"), ("ACHIEVEMENTS", "achievements")):
        items = _lines(s.get(key))
        if items:
            f += section(title) + [bullets(items)]
    doc.build(f)
    buf.seek(0)
    return buf


def ats_report(s):
    """Simple readiness checklist shown on the resume page: [(ok, message)]."""
    sk = _skills(s.get("skills"))
    chk = [
        (bool(s.get("email") and s.get("phone")), "Email and phone number present"),
        (bool(s.get("linkedin") or s.get("github")), "LinkedIn or GitHub link added"),
        (len((s.get("summary") or "").split()) >= 20, "Professional summary of 20+ words"),
        (len(sk) >= 6, "At least 6 skills listed (use exact keywords like 'Python', 'SQL', 'React')"),
        (len(_blocks(s.get("projects"))) >= 2, "At least 2 projects with bullet points"),
        (bool(_blocks(s.get("experience")) or _lines(s.get("certifications"))), "Internship/experience or certifications added"),
        (all(s.get(k) is not None for k in ("tenth_pct", "puc_pct", "ug_pct")), "10th, PUC and graduation marks filled"),
    ]
    return chk, round(100 * sum(1 for ok, _ in chk if ok) / len(chk))
