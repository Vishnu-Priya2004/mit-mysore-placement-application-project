# MIT Mysore - College Placement Management System

Web app for the Training & Placement Cell of **Maharaja Institute of Technology Mysore**.
Built with Python Flask + SQLite (no database server needed).

## Quick start

```bash
python -m venv venv
venv\Scripts\activate          # Windows      (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
python app.py                  # open http://127.0.0.1:5000
```

Optional demo data (3 companies, 4 jobs, 4 students): `python seed_demo.py`

**Placement officer (TPO) login:** `tpo@mitmysore.edu.in` / `admin123`
**Demo students** (after seeding): `ananya@example.com`, `karthik@example.com`, `meghana@example.com`, `rahul@example.com` / `student123`

Change the admin login before real use:
`set ADMIN_EMAIL=you@college.edu` and `set ADMIN_PASSWORD=strongpass` (Linux/Mac: `export ...`) **before the first run** (the admin is created when the database is first created). Also set `SECRET_KEY` in production.

## How screening works

1. The TPO adds a company and posts a job with the minimum criteria from the company's job description:
   minimum **10th %**, minimum **PUC / 12th / Diploma %**, minimum **graduation (BE) %**, maximum active backlogs, eligible branches, deadline.
2. A student applies. **Before the application is accepted, the system screens it automatically** against those criteria.
   - All criteria met -> status **Applied** (goes to the company's list).
   - Any criterion missed -> status **Screening Failed**, with the exact reasons saved (e.g. "10th %: required 70% minimum, you have 60%").
3. The TPO moves passed applications through **Shortlisted -> Interview -> Selected / Rejected**.
4. Students see eligibility (Eligible / Not eligible) on every job *before* applying. The TPO can open "Eligible" on any job to preview which students qualify.

BE CGPA is converted with the VTU formula `(CGPA - 0.75) x 10`. Skill match % against the job's required skills is shown but never blocks an application.

## ATS-friendly resume

Students get a resume generated from their profile (PDF and plain text) following ATS rules: single column, no tables/images/icons/text boxes, standard font (Helvetica), standard headings (Summary, Education, Skills, Projects, Experience, Certifications, Achievements), plain bullets, selectable text. An "ATS readiness" checklist shows what is missing from the profile.

## Features

- Student: register/login (email or USN), academic profile, browse jobs with eligibility check, apply, track status, resume download
- TPO: dashboard, companies, job drives with criteria, applications filter by job/status, status updates, eligible-student preview, student list, download any student's resume, CSV export of applications and students
- Security: hashed passwords, CSRF protection on all forms, role-based access

## Project layout

```
app.py            routes, database, auth
screening.py      eligibility rules + skill matching
resume.py         ATS-friendly PDF / text resume
seed_demo.py      optional demo data
templates/, static/
instance/         SQLite database is created here (placement.db)
```

To change branches offered, edit `BRANCHES` at the top of `app.py`.
For deployment use a production server, e.g. `pip install waitress` then `waitress-serve --port=8000 app:app`.
