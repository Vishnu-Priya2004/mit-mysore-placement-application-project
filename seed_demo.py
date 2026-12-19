"""Load demo data (optional):  python seed_demo.py
Creates 3 companies, 4 jobs and 4 students (password for all students: student123)."""
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from app import app, run, q

DEADLINE = (date.today() + timedelta(days=30)).isoformat()

with app.app_context():
    if q("SELECT 1 FROM companies", one=True):
        raise SystemExit("Data already present - skipping demo seed.")
    c = {n: run("INSERT INTO companies(name,website,description) VALUES(?,?,?)", (n, w, d)) for n, w, d in [
        ("Infosys", "infosys.com", "Global IT services and consulting."),
        ("TCS", "tcs.com", "IT services, consulting and business solutions."),
        ("Bosch Global Software", "bosch.in", "Engineering and software for mobility."),
    ]}
    jobs = [
        (c["Infosys"], "Systems Engineer", "Develop and test enterprise applications.", "Mysuru / Bengaluru", 3.6, 60, 60, 60, 0, "ALL", "Java, SQL, Data Structures", DEADLINE),
        (c["TCS"], "Assistant System Engineer", "Software development and support.", "Bengaluru", 3.36, 60, 60, 60, 0, "CSE,ISE,AIML,ECE,EEE", "Python, SQL, Communication", DEADLINE),
        (c["Bosch Global Software"], "Software Engineer", "Embedded and cloud software.", "Bengaluru", 7.0, 75, 75, 70, 0, "CSE,ISE,AIML,ECE,EEE", "C, C++, Python, Git, Linux", DEADLINE),
        (c["Infosys"], "Specialist Programmer", "High-end product engineering.", "Mysuru", 9.5, 85, 85, 80, 0, "CSE,ISE,AIML", "Data Structures, Algorithms, Java, Python", DEADLINE),
    ]
    for j in jobs:
        run("""INSERT INTO jobs(company_id,title,description,location,package_lpa,min_tenth,min_puc,min_ug,max_backlogs,
               branches,required_skills,deadline) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", j)
    students = [
        ("4MH22CS001", "Ananya Rao", "ananya@example.com", "CSE", 92, 90, 84, 0, "Python, Java, SQL, Data Structures, Algorithms, Git, React"),
        ("4MH22IS014", "Karthik Gowda", "karthik@example.com", "ISE", 78, 72, 68, 0, "Java, SQL, HTML, CSS, JavaScript, Git"),
        ("4MH22EC030", "Meghana S", "meghana@example.com", "ECE", 66, 61, 64, 0, "C, C++, Embedded C, Linux, Python"),
        ("4MH22ME007", "Rahul Naik", "rahul@example.com", "ME", 58, 55, 59, 2, "AutoCAD, SolidWorks"),
    ]
    for usn, name, email, br, t, p, u, bl, sk in students:
        uid = run("INSERT INTO users(email,password_hash,role) VALUES(?,?,'student')", (email, generate_password_hash("student123")))
        run("""INSERT INTO students(user_id,usn,name,phone,city,branch,year_of_passing,tenth_pct,tenth_school,tenth_year,
               puc_pct,puc_college,puc_year,ug_pct,ug_raw,ug_scale,backlogs,skills,summary,projects)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (uid, usn, name, "9876543210", "Mysuru, Karnataka", br, 2026, t, "Sample High School", 2018, p,
             "Sample PU College", 2020, u, u, "percentage", bl, sk,
             f"Final-year {br} student seeking an entry-level software role where I can apply strong fundamentals in problem solving and build reliable products.",
             "Placement Portal, Python Flask SQLite\nBuilt a web app for managing campus applications\nImplemented role-based login and CSV reports\n\nWeather Dashboard, JavaScript API\nDisplayed live forecasts for 5 cities\nCached API calls to cut response time"))
    print("Demo data loaded.")
