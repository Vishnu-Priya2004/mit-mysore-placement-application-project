"""Eligibility screening + skill matching.

A student is screened automatically at the moment of applying, against the
minimum criteria set by the company/TPO in the job description:
  * 10th (SSLC) percentage
  * PUC / 12th / Diploma percentage
  * Graduation (BE) aggregate percentage
  * Maximum active backlogs
  * Allowed branches
"""
import re
from datetime import date


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def screen(student, job):
    """Return {'passed': bool, 'checks': [...], 'reasons': str}."""
    checks = []

    def add(label, required, actual, ok):
        checks.append({"label": label, "required": required, "actual": actual, "ok": ok})

    for field, col, label in (
        ("tenth_pct", "min_tenth", "10th (SSLC) %"),
        ("puc_pct", "min_puc", "PUC / 12th / Diploma %"),
        ("ug_pct", "min_ug", "Graduation (BE) aggregate %"),
    ):
        req = _num(job[col]) or 0.0
        act = _num(student[field])
        ok = act is not None and act >= req
        add(label, f"{req:g}% minimum", "-" if act is None else f"{act:g}%", ok)

    max_bl = _num(job["max_backlogs"])
    bl = int(_num(student["backlogs"]) or 0)
    if max_bl is None:
        add("Active backlogs", "No limit", str(bl), True)
    else:
        add("Active backlogs", f"{int(max_bl)} maximum", str(bl), bl <= max_bl)

    allowed = [b.strip() for b in (job["branches"] or "ALL").split(",") if b.strip()]
    if "ALL" in allowed or not allowed:
        add("Branch", "All branches", student["branch"] or "-", True)
    else:
        add("Branch", ", ".join(allowed), student["branch"] or "-", student["branch"] in allowed)

    failed = [f'{c["label"]}: required {c["required"]}, you have {c["actual"]}' for c in checks if not c["ok"]]
    return {"passed": not failed, "checks": checks, "reasons": "; ".join(failed)}


def _tokens(text):
    return [t.strip().lower() for t in re.split(r"[,\n;/|]+", text or "") if t.strip()]


def skill_match(student_skills, required_skills):
    """Return (matched, missing, percent). Informational - never blocks an application."""
    req = _tokens(required_skills)
    if not req:
        return [], [], 100
    hay = " , ".join(_tokens(student_skills))
    matched, missing = [], []
    for r in req:
        pat = r"(?<![a-z0-9+#])" + re.escape(r) + r"(?![a-z0-9+#])"
        (matched if re.search(pat, hay) else missing).append(r)
    return matched, missing, round(100 * len(matched) / len(req))


def deadline_passed(job):
    d = job["deadline"]
    if not d:
        return False
    try:
        return date.today() > date.fromisoformat(d)
    except ValueError:
        return False
