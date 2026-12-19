"""MIT Mysore - College Placement Management System (Flask + SQLite)."""
import csv
import io
import os
import secrets
import sqlite3
from datetime import date
from functools import wraps

from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, send_file, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from resume import ats_report, build_pdf, build_text
from screening import deadline_passed, screen, skill_match

BASE = os.path.dirname(os.path.abspath(__file__))
INSTANCE = os.path.join(BASE, "instance")
os.makedirs(INSTANCE, exist_ok=True)
DB_PATH = os.environ.get("PLACEMENT_DB", os.path.join(INSTANCE, "placement.db"))

COLLEGE_NAME = "Maharaja Institute of Technology Mysore"
COLLEGE_SHORT = "MIT Mysore"
BRANCHES = {  # edit to match the college's current intake
    "CSE": "Computer Science & Engineering",
    "ISE": "Information Science & Engineering",
    "AIML": "Artificial Intelligence & Machine Learning",
    "ECE": "Electronics & Communication Engineering",
    "EEE": "Electrical & Electronics Engineering",
    "ME": "Mechanical Engineering",
    "CV": "Civil Engineering",
}
STATUSES = ["Screening Failed", "Applied", "Shortlisted", "Interview", "Selected", "Rejected"]
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "tpo@mitmysore.edu.in")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

app = Flask(__name__)


def _secret():
    path = os.path.join(INSTANCE, "secret.key")
    if not os.path.exists(path):
        with open(path, "w") as f:
            f.write(secrets.token_hex(32))
    return open(path).read().strip()


app.secret_key = os.environ.get("SECRET_KEY") or _secret()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('student','admin'))
);
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER UNIQUE NOT NULL REFERENCES users(id),
  usn TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  phone TEXT, city TEXT, linkedin TEXT, github TEXT,
  branch TEXT, year_of_passing INTEGER,
  tenth_pct REAL, tenth_school TEXT, tenth_year INTEGER,
  puc_pct REAL, puc_college TEXT, puc_year INTEGER,
  ug_pct REAL, ug_raw REAL, ug_scale TEXT DEFAULT 'percentage',
  backlogs INTEGER DEFAULT 0,
  skills TEXT, summary TEXT, projects TEXT, experience TEXT,
  certifications TEXT, achievements TEXT
);
CREATE TABLE IF NOT EXISTS companies(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, website TEXT, description TEXT
);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL REFERENCES companies(id),
  title TEXT NOT NULL, description TEXT, location TEXT, package_lpa REAL,
  min_tenth REAL DEFAULT 0, min_puc REAL DEFAULT 0, min_ug REAL DEFAULT 0,
  max_backlogs INTEGER, branches TEXT DEFAULT 'ALL',
  required_skills TEXT, deadline TEXT,
  active INTEGER DEFAULT 1,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS applications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL REFERENCES jobs(id),
  student_id INTEGER NOT NULL REFERENCES students(id),
  status TEXT NOT NULL,
  screening_reasons TEXT,
  skill_pct INTEGER,
  applied_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
  UNIQUE(job_id, student_id)
);
"""


# ----------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_):
    db = g.pop("db", None)
    if db:
        db.close()


def q(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def run(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur.lastrowid


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
        db.execute("INSERT INTO users(email,password_hash,role) VALUES(?,?,'admin')",
                   (ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD)))
    db.commit()
    db.close()


init_db()


# ------------------------------------------------------------ auth / security
@app.before_request
def csrf_protect():
    if request.method == "POST":
        if not session.get("_csrf") or request.form.get("_csrf") != session["_csrf"]:
            abort(400, "Invalid or missing CSRF token. Go back and reload the page.")


@app.context_processor
def inject():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_hex(16)
    return dict(csrf_token=session["_csrf"], role=session.get("role"), COLLEGE_NAME=COLLEGE_NAME,
                COLLEGE_SHORT=COLLEGE_SHORT, BRANCHES=BRANCHES, today=date.today().isoformat())


def login_required(role):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if session.get("role") != role:
                flash("Please log in to continue.", "warn")
                return redirect(url_for("login"))
            return fn(*a, **kw)
        return wrapper
    return deco


def current_student():
    return q("SELECT * FROM students WHERE user_id=?", (session["uid"],), one=True)


def profile_complete(s):
    return all(s[k] is not None for k in ("tenth_pct", "puc_pct", "ug_pct")) and bool(s["branch"])


def fnum(name, lo=0, hi=100, required=False):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        if required:
            raise ValueError(f"{name.replace('_', ' ')} is required")
        return None
    v = float(raw)
    if not lo <= v <= hi:
        raise ValueError(f"{name.replace('_', ' ')} must be between {lo} and {hi}")
    return v


def inum(name):
    raw = (request.form.get(name) or "").strip()
    return int(raw) if raw else None


@app.route("/")
def index():
    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))
    if session.get("role") == "student":
        return redirect(url_for("student_dashboard"))
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        email, usn, name = f["email"].strip().lower(), f["usn"].strip().upper(), f["name"].strip()
        if len(f["password"]) < 6:
            flash("Password must be at least 6 characters.", "error")
        elif q("SELECT 1 FROM users WHERE email=?", (email,), one=True):
            flash("That email is already registered.", "error")
        elif q("SELECT 1 FROM students WHERE usn=?", (usn,), one=True):
            flash("That USN is already registered.", "error")
        else:
            uid = run("INSERT INTO users(email,password_hash,role) VALUES(?,?,'student')",
                      (email, generate_password_hash(f["password"])))
            run("INSERT INTO students(user_id,usn,name,phone) VALUES(?,?,?,?)",
                (uid, usn, name, f.get("phone", "").strip()))
            session.clear()
            session.update(uid=uid, role="student")
            flash("Account created. Complete your academic profile to start applying.", "ok")
            return redirect(url_for("student_profile"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        ident = request.form["email"].strip().lower()
        u = q("SELECT * FROM users WHERE email=?", (ident,), one=True)
        if not u:  # allow login with USN too
            s = q("SELECT user_id FROM students WHERE usn=?", (ident.upper(),), one=True)
            u = q("SELECT * FROM users WHERE id=?", (s["user_id"],), one=True) if s else None
        if u and check_password_hash(u["password_hash"], request.form["password"]):
            session.clear()
            session.update(uid=u["id"], role=u["role"])
            return redirect(url_for("index"))
        flash("Invalid email/USN or password.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("index"))


# ------------------------------------------------------------------ student
@app.route("/student")
@login_required("student")
def student_dashboard():
    s = current_student()
    apps = q("""SELECT a.*, j.title, c.name company FROM applications a
                JOIN jobs j ON j.id=a.job_id JOIN companies c ON c.id=j.company_id
                WHERE a.student_id=? ORDER BY a.applied_at DESC""", (s["id"],))
    counts = {st: sum(1 for a in apps if a["status"] == st) for st in STATUSES}
    eligible = 0
    if profile_complete(s):
        for j in q("SELECT * FROM jobs WHERE active=1"):
            if not deadline_passed(j) and screen(s, j)["passed"]:
                eligible += 1
    return render_template("student/dashboard.html", s=s, apps=apps[:5], counts=counts,
                           complete=profile_complete(s), eligible=eligible, total=len(apps))


@app.route("/student/profile", methods=["GET", "POST"])
@login_required("student")
def student_profile():
    s = current_student()
    if request.method == "POST":
        f = request.form
        try:
            scale = f.get("ug_scale", "percentage")
            raw = fnum("ug_raw", 0, 100 if scale == "percentage" else 10)
            ug_pct = None if raw is None else (raw if scale == "percentage" else round((raw - 0.75) * 10, 2))
            branch = f.get("branch")
            if branch not in BRANCHES:
                raise ValueError("Select your branch")
            run("""UPDATE students SET name=?,phone=?,city=?,linkedin=?,github=?,branch=?,year_of_passing=?,
                   tenth_pct=?,tenth_school=?,tenth_year=?,puc_pct=?,puc_college=?,puc_year=?,
                   ug_pct=?,ug_raw=?,ug_scale=?,backlogs=?,skills=?,summary=?,projects=?,experience=?,
                   certifications=?,achievements=? WHERE id=?""",
                (f["name"].strip(), f.get("phone", "").strip(), f.get("city", "").strip(),
                 f.get("linkedin", "").strip(), f.get("github", "").strip(), branch, inum("year_of_passing"),
                 fnum("tenth_pct", required=True), f.get("tenth_school", "").strip(), inum("tenth_year"),
                 fnum("puc_pct", required=True), f.get("puc_college", "").strip(), inum("puc_year"),
                 ug_pct, raw, scale, inum("backlogs") or 0,
                 f.get("skills", "").strip(), f.get("summary", "").strip(), f.get("projects", "").strip(),
                 f.get("experience", "").strip(), f.get("certifications", "").strip(),
                 f.get("achievements", "").strip(), s["id"]))
            flash("Profile saved.", "ok")
            return redirect(url_for("student_profile"))
        except ValueError as e:
            flash(str(e), "error")
            s = {**dict(s), **f.to_dict()}
    return render_template("student/profile.html", s=s)


@app.route("/student/jobs")
@login_required("student")
def student_jobs():
    s = current_student()
    jobs = q("""SELECT j.*, c.name company FROM jobs j JOIN companies c ON c.id=j.company_id
                WHERE j.active=1 ORDER BY j.created_at DESC""")
    applied = {r["job_id"]: r["status"] for r in q("SELECT job_id,status FROM applications WHERE student_id=?", (s["id"],))}
    rows = []
    for j in jobs:
        res = screen(s, j) if profile_complete(s) else None
        rows.append(dict(j=j, eligible=None if res is None else res["passed"], applied=applied.get(j["id"]),
                         closed=deadline_passed(j)))
    return render_template("student/jobs.html", rows=rows, complete=profile_complete(s))


@app.route("/student/jobs/<int:job_id>")
@login_required("student")
def student_job(job_id):
    s = current_student()
    j = q("SELECT j.*, c.name company, c.website, c.description cdesc FROM jobs j JOIN companies c ON c.id=j.company_id WHERE j.id=?",
          (job_id,), one=True) or abort(404)
    res = screen(s, j) if profile_complete(s) else None
    matched, missing, pct = skill_match(s["skills"], j["required_skills"])
    app_row = q("SELECT * FROM applications WHERE job_id=? AND student_id=?", (job_id, s["id"]), one=True)
    return render_template("student/job.html", j=j, res=res, matched=matched, missing=missing, pct=pct,
                           app=app_row, closed=deadline_passed(j), complete=profile_complete(s))


@app.post("/student/jobs/<int:job_id>/apply")
@login_required("student")
def apply(job_id):
    s = current_student()
    j = q("SELECT * FROM jobs WHERE id=? AND active=1", (job_id,), one=True) or abort(404)
    if not profile_complete(s):
        flash("Complete your academic profile (10th, PUC, graduation) before applying.", "warn")
        return redirect(url_for("student_profile"))
    if deadline_passed(j):
        flash("The application deadline for this job has passed.", "error")
        return redirect(url_for("student_job", job_id=job_id))
    if q("SELECT 1 FROM applications WHERE job_id=? AND student_id=?", (job_id, s["id"]), one=True):
        flash("You have already applied for this job.", "warn")
        return redirect(url_for("student_job", job_id=job_id))
    res = screen(s, j)                                    # <-- automatic screening
    _, _, pct = skill_match(s["skills"], j["required_skills"])
    status = "Applied" if res["passed"] else "Screening Failed"
    run("INSERT INTO applications(job_id,student_id,status,screening_reasons,skill_pct) VALUES(?,?,?,?,?)",
        (job_id, s["id"], status, res["reasons"], pct))
    if res["passed"]:
        flash("Screening passed - your application has been submitted to the company.", "ok")
    else:
        flash("Screening failed: you do not meet the minimum criteria for this job.", "error")
    return redirect(url_for("student_applications"))


@app.route("/student/applications")
@login_required("student")
def student_applications():
    s = current_student()
    apps = q("""SELECT a.*, j.title, c.name company, j.package_lpa FROM applications a
                JOIN jobs j ON j.id=a.job_id JOIN companies c ON c.id=j.company_id
                WHERE a.student_id=? ORDER BY a.applied_at DESC""", (s["id"],))
    return render_template("student/applications.html", apps=apps)


def _resume_data(s):
    d = dict(s)
    d["branch_name"] = BRANCHES.get(d.get("branch"), d.get("branch"))
    d["email"] = q("SELECT email FROM users WHERE id=?", (d["user_id"],), one=True)["email"]
    return d


@app.route("/student/resume")
@login_required("student")
def student_resume():
    d = _resume_data(current_student())
    checks, score = ats_report(d)
    return render_template("student/resume.html", text=build_text(d), checks=checks, score=score)


@app.route("/student/resume.pdf")
@login_required("student")
def student_resume_pdf():
    d = _resume_data(current_student())
    return send_file(build_pdf(d), mimetype="application/pdf", as_attachment=True,
                     download_name=f"{d['name'].replace(' ', '_')}_Resume_ATS.pdf")


@app.route("/student/resume.txt")
@login_required("student")
def student_resume_txt():
    d = _resume_data(current_student())
    return Response(build_text(d), mimetype="text/plain",
                    headers={"Content-Disposition": f"attachment; filename={d['name'].replace(' ', '_')}_Resume_ATS.txt"})


# -------------------------------------------------------------------- admin
@app.route("/admin")
@login_required("admin")
def admin_dashboard():
    stat = lambda sql: q(sql, one=True)[0]
    stats = dict(
        students=stat("SELECT COUNT(*) FROM students"),
        companies=stat("SELECT COUNT(*) FROM companies"),
        jobs=stat("SELECT COUNT(*) FROM jobs WHERE active=1"),
        applications=stat("SELECT COUNT(*) FROM applications"),
        failed=stat("SELECT COUNT(*) FROM applications WHERE status='Screening Failed'"),
        selected=stat("SELECT COUNT(*) FROM applications WHERE status='Selected'"),
    )
    by_company = q("""SELECT c.name, COUNT(a.id) apps,
                      SUM(a.status='Selected') selected FROM companies c
                      LEFT JOIN jobs j ON j.company_id=c.id LEFT JOIN applications a ON a.job_id=j.id
                      GROUP BY c.id ORDER BY apps DESC LIMIT 8""")
    return render_template("admin/dashboard.html", stats=stats, by_company=by_company)


@app.route("/admin/companies", methods=["GET", "POST"])
@login_required("admin")
def admin_companies():
    if request.method == "POST":
        f = request.form
        run("INSERT INTO companies(name,website,description) VALUES(?,?,?)",
            (f["name"].strip(), f.get("website", "").strip(), f.get("description", "").strip()))
        flash("Company added.", "ok")
        return redirect(url_for("admin_companies"))
    rows = q("""SELECT c.*, (SELECT COUNT(*) FROM jobs WHERE company_id=c.id) jobs FROM companies c ORDER BY name""")
    return render_template("admin/companies.html", rows=rows)


def _job_from_form():
    f = request.form
    branches = f.getlist("branches")
    return (int(f["company_id"]), f["title"].strip(), f.get("description", "").strip(), f.get("location", "").strip(),
            fnum("package_lpa", 0, 1000), fnum("min_tenth") or 0, fnum("min_puc") or 0, fnum("min_ug") or 0,
            inum("max_backlogs"), "ALL" if not branches or len(branches) == len(BRANCHES) else ",".join(branches),
            f.get("required_skills", "").strip(), f.get("deadline") or None)


@app.route("/admin/jobs")
@login_required("admin")
def admin_jobs():
    rows = q("""SELECT j.*, c.name company,
                (SELECT COUNT(*) FROM applications WHERE job_id=j.id) apps,
                (SELECT COUNT(*) FROM applications WHERE job_id=j.id AND status='Screening Failed') failed
                FROM jobs j JOIN companies c ON c.id=j.company_id ORDER BY j.created_at DESC""")
    return render_template("admin/jobs.html", rows=rows)


@app.route("/admin/jobs/new", methods=["GET", "POST"])
@app.route("/admin/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@login_required("admin")
def admin_job_form(job_id=None):
    job = q("SELECT * FROM jobs WHERE id=?", (job_id,), one=True) if job_id else None
    if job_id and not job:
        abort(404)
    companies = q("SELECT * FROM companies ORDER BY name")
    if not companies:
        flash("Add a company first.", "warn")
        return redirect(url_for("admin_companies"))
    if request.method == "POST":
        try:
            vals = _job_from_form()
            if job:
                run("""UPDATE jobs SET company_id=?,title=?,description=?,location=?,package_lpa=?,min_tenth=?,min_puc=?,
                       min_ug=?,max_backlogs=?,branches=?,required_skills=?,deadline=? WHERE id=?""", (*vals, job_id))
                flash("Job updated. (Existing applications keep their original screening result.)", "ok")
            else:
                run("""INSERT INTO jobs(company_id,title,description,location,package_lpa,min_tenth,min_puc,min_ug,
                       max_backlogs,branches,required_skills,deadline) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", vals)
                flash("Job posted.", "ok")
            return redirect(url_for("admin_jobs"))
        except ValueError as e:
            flash(str(e), "error")
    return render_template("admin/job_form.html", job=job, companies=companies,
                           selected=(job["branches"].split(",") if job and job["branches"] != "ALL" else []))


@app.post("/admin/jobs/<int:job_id>/toggle")
@login_required("admin")
def admin_job_toggle(job_id):
    run("UPDATE jobs SET active=1-active WHERE id=?", (job_id,))
    return redirect(url_for("admin_jobs"))


@app.route("/admin/jobs/<int:job_id>/eligible")
@login_required("admin")
def admin_job_eligible(job_id):
    j = q("SELECT j.*, c.name company FROM jobs j JOIN companies c ON c.id=j.company_id WHERE j.id=?", (job_id,),
          one=True) or abort(404)
    applied = {r["student_id"] for r in q("SELECT student_id FROM applications WHERE job_id=?", (job_id,))}
    rows = []
    for s in q("SELECT * FROM students ORDER BY name"):
        if profile_complete(s):
            res = screen(s, j)
            rows.append(dict(s=s, ok=res["passed"], reasons=res["reasons"], applied=s["id"] in applied))
    return render_template("admin/eligible.html", j=j, rows=rows)


def _applications_query():
    job, status = request.args.get("job", ""), request.args.get("status", "")
    sql = """SELECT a.*, s.name, s.usn, s.branch, s.tenth_pct, s.puc_pct, s.ug_pct, s.backlogs, s.user_id,
             j.title, c.name company FROM applications a
             JOIN students s ON s.id=a.student_id JOIN jobs j ON j.id=a.job_id JOIN companies c ON c.id=j.company_id WHERE 1=1"""
    args = []
    if job:
        sql += " AND a.job_id=?"; args.append(job)
    if status:
        sql += " AND a.status=?"; args.append(status)
    return q(sql + " ORDER BY a.applied_at DESC", args), job, status


@app.route("/admin/applications")
@login_required("admin")
def admin_applications():
    rows, job, status = _applications_query()
    jobs = q("SELECT j.id, j.title, c.name company FROM jobs j JOIN companies c ON c.id=j.company_id ORDER BY c.name")
    return render_template("admin/applications.html", rows=rows, jobs=jobs, job=job, status=status, STATUSES=STATUSES)


@app.post("/admin/applications/<int:app_id>/status")
@login_required("admin")
def admin_app_status(app_id):
    st = request.form.get("status")
    if st not in STATUSES:
        abort(400)
    run("UPDATE applications SET status=?, updated_at=CURRENT_TIMESTAMP WHERE id=?", (st, app_id))
    flash("Status updated.", "ok")
    return redirect(request.form.get("next") or url_for("admin_applications"))


@app.route("/admin/students")
@login_required("admin")
def admin_students():
    rows = q("""SELECT s.*, u.email, (SELECT COUNT(*) FROM applications WHERE student_id=s.id) apps,
                (SELECT COUNT(*) FROM applications WHERE student_id=s.id AND status='Selected') offers
                FROM students s JOIN users u ON u.id=s.user_id ORDER BY s.name""")
    return render_template("admin/students.html", rows=rows)


@app.route("/admin/students/<int:sid>/resume.pdf")
@login_required("admin")
def admin_student_resume(sid):
    s = q("SELECT * FROM students WHERE id=?", (sid,), one=True) or abort(404)
    d = _resume_data(s)
    return send_file(build_pdf(d), mimetype="application/pdf", download_name=f"{d['name'].replace(' ', '_')}_Resume_ATS.pdf")


def _csv(header, rows, name):
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    w.writerows(rows)
    return Response(out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@app.route("/admin/export/applications.csv")
@login_required("admin")
def export_applications():
    rows, _, _ = _applications_query()
    return _csv(["USN", "Name", "Branch", "10th %", "PUC %", "UG %", "Backlogs", "Company", "Job", "Skill match %",
                 "Status", "Screening notes", "Applied at"],
                [[r["usn"], r["name"], r["branch"], r["tenth_pct"], r["puc_pct"], r["ug_pct"], r["backlogs"], r["company"],
                  r["title"], r["skill_pct"], r["status"], r["screening_reasons"], r["applied_at"]] for r in rows],
                "applications.csv")


@app.route("/admin/export/students.csv")
@login_required("admin")
def export_students():
    rows = q("SELECT s.*, u.email FROM students s JOIN users u ON u.id=s.user_id ORDER BY s.usn")
    return _csv(["USN", "Name", "Email", "Phone", "Branch", "10th %", "PUC %", "UG %", "Backlogs", "Skills"],
                [[r["usn"], r["name"], r["email"], r["phone"], r["branch"], r["tenth_pct"], r["puc_pct"], r["ug_pct"],
                  r["backlogs"], r["skills"]] for r in rows], "students.csv")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", host="127.0.0.1", port=5000)
