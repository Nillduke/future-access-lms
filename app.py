from pathlib import Path
from flask import Flask, render_template, send_file, request, redirect, url_for, session, flash, abort, g
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
import sqlite3
import os
from database import mysql_connection, init_mysql, IntegrityErrors
import secrets
import hmac
import hashlib
from datetime import date
from python_topics import GROUPS
from chapter_content import CHAPTERS


app = Flask(__name__)
BASE = Path(__file__).resolve().parent
keyfile = BASE / ".session-key"
if not keyfile.exists():
    keyfile.write_text(secrets.token_hex(32), encoding="ascii")
app.secret_key = keyfile.read_text(encoding="ascii").strip()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1", MAX_CONTENT_LENGTH=6 * 1024 * 1024)
DB = BASE / "lms.sqlite3"

def db():
    if "db" not in g:
        if os.environ.get("MYSQL_DATABASE"):
            g.db = mysql_connection()
        else:
            g.db = sqlite3.connect(DB)
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()

def init_db():
    with app.app_context():
        if os.environ.get("MYSQL_DATABASE"):
            init_mysql(db())
            init_security_tables(db(), True)
            init_admin_tables(db(), True)
            init_mail_tables(db(), True)
            init_content_tables(db(), True)
            init_github_tables(db(), True)
            init_timeline_tables(db(), True)
            init_course_type_tables(db(), True)
            init_course_library(db(), True)
            return
        db().executescript("""
        CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT NOT NULL, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('teacher','student')));
        CREATE TABLE IF NOT EXISTS assignments (id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL, chapter INTEGER NOT NULL, due_date TEXT, created_by INTEGER NOT NULL REFERENCES users(id), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS submissions (id INTEGER PRIMARY KEY, assignment_id INTEGER NOT NULL REFERENCES assignments(id), student_id INTEGER NOT NULL REFERENCES users(id), answer TEXT NOT NULL, submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, feedback TEXT, score INTEGER CHECK(score BETWEEN 0 AND 100), UNIQUE(assignment_id,student_id));
        CREATE TABLE IF NOT EXISTS progress (user_id INTEGER NOT NULL REFERENCES users(id), chapter INTEGER NOT NULL, completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(user_id,chapter));
        CREATE TABLE IF NOT EXISTS homework_files (id INTEGER PRIMARY KEY, submission_id INTEGER NOT NULL REFERENCES submissions(id), stored_name TEXT NOT NULL UNIQUE, original_name TEXT NOT NULL, size INTEGER NOT NULL, uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS courses (id INTEGER PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
        INSERT OR IGNORE INTO courses(id,title,description) VALUES(1,'Python, Full-Stack Web Development and AI Engineering','Learn Python fundamentals and build practical applications.');
        CREATE TABLE IF NOT EXISTS batches (id INTEGER PRIMARY KEY, course_id INTEGER NOT NULL REFERENCES courses(id), name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS enrollments (batch_id INTEGER NOT NULL REFERENCES batches(id), student_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(batch_id,student_id));
        CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('class','event','webinar')), description TEXT NOT NULL DEFAULT '', batch_id INTEGER REFERENCES batches(id), start_utc TEXT NOT NULL, timezone TEXT NOT NULL, duration INTEGER NOT NULL, provider TEXT NOT NULL CHECK(provider IN ('manual','zoom')), join_url TEXT, zoom_id TEXT, status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','cancelled')), created_by INTEGER NOT NULL REFERENCES users(id));
        """)
        init_security_tables(db(), False)
        init_admin_tables(db(), False)
        init_mail_tables(db(), False)
        init_content_tables(db(), False)
        init_github_tables(db(), False)
        init_timeline_tables(db(), False)
        init_course_type_tables(db(), False)
        init_course_library(db(), False)
        db().commit()

def auth_version(password_hash, factor=""):
    return hmac.new(app.secret_key.encode(), (password_hash + "|" + factor).encode(), hashlib.sha256).hexdigest()

@app.before_request
def security():
    g.user = None
    if session.get("user_id"):
        account = db().execute("SELECT id,name,username,role,password FROM users WHERE id=?", (session["user_id"],)).fetchone()
        factor = security_record(account["id"])["secret"] or "" if account else ""
        if account and hmac.compare_digest(session.get("auth_version", ""), auth_version(account["password"], factor)):
            g.user = {key: account[key] for key in ("id", "name", "username", "role")}
            if db().execute("SELECT user_id FROM admin_users WHERE user_id=?",(account["id"],)).fetchone(): g.user["role"] = "admin"
        else:
            session.clear()
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    if request.method == "POST":
        if not secrets.compare_digest(session.get("csrf", ""), request.form.get("csrf", "")):
            abort(400, "Invalid form token. Refresh and try again.")

@app.context_processor
def globals_for_templates():
    return {"user": g.user, "csrf": session.get("csrf", "")}

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not g.user:
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapped

def teacher_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] not in ("teacher", "admin"): abort(403)
        return fn(*args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user['role'] != 'admin': abort(403)
        return fn(*args, **kwargs)
    return wrapped

def python_course_required(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user['role'] != 'admin' and not db().execute('SELECT 1 FROM course_memberships WHERE course_id=1 AND user_id=?',(g.user['id'],)).fetchone():
            abort(403, 'Ask an administrator to assign you to the Python course.')
        return fn(*args, **kwargs)
    return wrapped

@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user: return redirect(url_for("dashboard"))
    if request.method == "POST":
        account = db().execute("SELECT * FROM users WHERE username=?", (request.form.get("username", "").strip(),)).fetchone()
        if account:
            record = security_record(account["id"])
            if record["locked_until"] > int(time.time()):
                flash("Too many attempts. Please wait before trying again.", "error")
                return render_template("auth.html", register=False, first=False), 429
            if check_password_hash(account["password"], request.form.get("password", "")):
                if record["secret"]:
                    session.clear(); session["pending_user"] = account["id"]; session["pending_until"] = int(time.time()) + 300
                    session["pending_version"] = auth_version(account["password"], record["secret"]); session["csrf"] = secrets.token_urlsafe(32)
                    return redirect(url_for("two_factor_challenge"))
                clear_failures(account["id"]); complete_login(account, "")
                return redirect(url_for("dashboard"))
            record_failure(account["id"])
        flash("Invalid username or password.", "error")
    first = db().execute("SELECT count(*) FROM users").fetchone()[0] == 0
    return render_template("auth.html", register=False, first=first)

@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.get("/python-library")
@python_course_required
def python_library():
    query = request.args.get("q", "").strip()[:100]
    groups = []
    for idx, (title, summary, code, topics) in enumerate(GROUPS):
        all_topics = topics.split("|")
        matching = [topic for topic in all_topics if query.casefold() in topic.casefold()]
        if not query or query.casefold() in title.casefold() or query.casefold() in summary.casefold():
            matching = all_topics
        if matching:
            groups.append({"id": idx, "title": title, "summary": summary, "topics": matching})
    return render_template("python_library.html", groups=groups, query=query, count=sum(len(g["topics"]) for g in groups))

@app.get("/python-library/<int:group_id>")
@python_course_required
def python_group(group_id):
    if group_id < 0 or group_id >= len(GROUPS): abort(404)
    title, summary, code, topics = GROUPS[group_id]
    return render_template("python_group.html", title=title, summary=summary, code=code, topics=topics.split("|"), group_id=group_id)

@app.get("/dashboard")
@login_required
def dashboard():
    assigned_courses=db().execute('SELECT c.id,c.title,cmf.filename AS feature_image,t.quantity AS timeline_quantity,t.unit AS timeline_unit FROM courses c LEFT JOIN course_media cmf ON cmf.course_id=c.id LEFT JOIN course_timelines ct ON ct.course_id=c.id LEFT JOIN timeline_options t ON t.id=ct.timeline_id JOIN course_memberships m ON m.course_id=c.id WHERE m.user_id=? ORDER BY c.title',(g.user['id'],)).fetchall() if g.user['role']!='admin' else db().execute('SELECT c.id,c.title,cmf.filename AS feature_image,t.quantity AS timeline_quantity,t.unit AS timeline_unit FROM courses c LEFT JOIN course_media cmf ON cmf.course_id=c.id LEFT JOIN course_timelines ct ON ct.course_id=c.id LEFT JOIN timeline_options t ON t.id=ct.timeline_id ORDER BY c.title').fetchall()
    if g.user["role"] in ("teacher", "admin"):
        if g.user['role']=='admin': assignments=db().execute("SELECT a.*, (SELECT COUNT(*) FROM submissions s WHERE s.assignment_id=a.id) AS submitted FROM assignments a ORDER BY a.id DESC").fetchall()
        else: assignments=db().execute("SELECT a.*, (SELECT COUNT(*) FROM submissions s JOIN teacher_students ts ON ts.student_id=s.student_id AND ts.teacher_id=? WHERE s.assignment_id=a.id) AS submitted FROM assignments a WHERE a.created_by=? AND EXISTS(SELECT 1 FROM assignment_courses ac JOIN course_memberships cm ON cm.course_id=ac.course_id WHERE ac.assignment_id=a.id AND cm.user_id=a.created_by) ORDER BY a.id DESC",(g.user['id'],g.user['id'])).fetchall()
        count = db().execute("SELECT count(*) FROM users WHERE role='student'").fetchone()[0]
        return render_template("dashboard.html", assignments=assignments, student_count=count, assigned_courses=assigned_courses)
    assignments = db().execute("SELECT a.*, s.id AS submission_id, s.score, s.feedback FROM assignments a LEFT JOIN submissions s ON s.assignment_id=a.id AND s.student_id=? WHERE EXISTS (SELECT 1 FROM assignment_courses ac JOIN course_memberships cm ON cm.course_id=ac.course_id WHERE ac.assignment_id=a.id AND cm.user_id=?) AND (EXISTS (SELECT 1 FROM admin_users ad WHERE ad.user_id=a.created_by) OR EXISTS (SELECT 1 FROM teacher_students ts WHERE ts.teacher_id=a.created_by AND ts.student_id=?)) ORDER BY a.id DESC", (g.user["id"],g.user["id"],g.user["id"])).fetchall()
    progress = {r["chapter"] for r in db().execute("SELECT chapter FROM progress WHERE user_id=?",(g.user["id"],))}
    return render_template("dashboard.html", assignments=assignments, progress=progress, assigned_courses=assigned_courses)

@app.route("/assignments/new", methods=["GET", "POST"])
@teacher_required
def assignment_new():
    courses=db().execute("SELECT id,title FROM courses ORDER BY title").fetchall() if g.user["role"]=="admin" else db().execute("SELECT c.id,c.title FROM courses c JOIN course_memberships m ON m.course_id=c.id WHERE m.user_id=? ORDER BY c.title",(g.user["id"],)).fetchall()
    if request.method == "POST":
        title=request.form.get("title","").strip(); description=clean_html(request.form.get("description","").strip()); due=request.form.get("due_date","").strip(); chapter=request.form.get("chapter",type=int); course_id=request.form.get("course_id",default=1,type=int)
        try:
            if due: date.fromisoformat(due)
        except ValueError: due = "invalid"
        valid_course=any(c["id"]==course_id for c in courses)
        valid_chapter=(chapter in range(1,9)) if course_id==1 and chapter else bool(db().execute("SELECT 1 FROM course_lessons WHERE course_id=? AND number=?",(course_id,chapter)).fetchone())
        if not title or len(title)>150 or not description or len(description)>10000 or not valid_course or not valid_chapter or due == "invalid":
            flash("Enter a title, instructions, an available chapter and a valid due date.", "error")
        else:
            assignment_id=db().execute("INSERT INTO assignments(title,description,chapter,due_date,created_by) VALUES(?,?,?,?,?)",(title,description,chapter,due or None,g.user["id"])).lastrowid
            db().execute("INSERT INTO assignment_courses(assignment_id,course_id) VALUES(?,?)",(assignment_id,course_id));db().commit()
            flash("Assignment created.", "success");return redirect(url_for("dashboard"))
    lessons=db().execute("SELECT course_id,number,title FROM course_lessons ORDER BY course_id,number").fetchall() if g.user["role"]=="admin" else db().execute("SELECT l.course_id,l.number,l.title FROM course_lessons l JOIN course_memberships cm ON cm.course_id=l.course_id WHERE cm.user_id=? ORDER BY l.course_id,l.number",(g.user["id"],)).fetchall()
    return render_template("assignment_form.html",courses=courses,lessons=lessons)

@app.route("/assignments/<int:assignment_id>", methods=["GET", "POST"])
@login_required
def assignment_detail(assignment_id):
    a=db().execute("SELECT a.*, ac.course_id, c.title AS course_title, u.name AS teacher FROM assignments a JOIN assignment_courses ac ON ac.assignment_id=a.id JOIN courses c ON c.id=ac.course_id JOIN users u ON u.id=a.created_by WHERE a.id=?",(assignment_id,)).fetchone()
    if not a: abort(404)
    if g.user['role']=='teacher' and a['created_by']!=g.user['id']: abort(404)
    if g.user['role']=='student' and not db().execute("SELECT 1 FROM admin_users WHERE user_id=? UNION SELECT 1 FROM teacher_students WHERE teacher_id=? AND student_id=?",(a['created_by'],a['created_by'],g.user['id'])).fetchone(): abort(404)
    if not can_access(db(),a['course_id']): abort(403)
    if request.method == "POST":
        if g.user["role"] != "student": abort(403)
        answer=request.form.get("answer","").strip()
        upload=request.files.get("homework")
        filename=secure_filename(upload.filename or "") if upload else ""
        prior=db().execute("SELECT id FROM submissions WHERE assignment_id=? AND student_id=?",(assignment_id,g.user["id"])).fetchone()
        prior_count=db().execute("SELECT count(*) FROM homework_files WHERE submission_id=?",(prior["id"],)).fetchone()[0] if prior else 0
        if upload and upload.filename and not filename:
            flash("Choose a file with a valid name.","error")
        elif not answer and not filename and prior_count == 0:
            flash("Enter an answer or attach a homework file.","error")
        elif len(answer)>20000:
            flash("Enter an answer of up to 20,000 characters.","error")
        elif filename and Path(filename).suffix.lower() not in {".py", ".txt", ".pdf", ".docx", ".zip", ".ipynb"}:
            flash("Choose a .py, .txt, .pdf, .docx, .zip or .ipynb file.","error")
        elif filename and prior_count>=5:
            flash("This submission already has five files.","error")
        else:
            content=upload.stream.read(5 * 1024 * 1024 + 1) if filename else None
            if content is not None and (len(content)==0 or len(content)>5 * 1024 * 1024):
                flash("Homework files must be non-empty and no larger than 5 MB.","error")
            else:
                stored=None
                try:
                    if content is not None:
                        folder=BASE / "homework_uploads"
                        folder.mkdir(mode=0o700,exist_ok=True)
                        stored=folder / secrets.token_hex(24)
                        with stored.open("xb") as target: target.write(content)
                    db().execute("INSERT INTO submissions(assignment_id,student_id,answer) VALUES(?,?,?) ON CONFLICT(assignment_id,student_id) DO UPDATE SET answer=excluded.answer,submitted_at=CURRENT_TIMESTAMP,feedback=NULL,score=NULL",(assignment_id,g.user["id"],answer))
                    submission_id=db().execute("SELECT id FROM submissions WHERE assignment_id=? AND student_id=?",(assignment_id,g.user["id"])).fetchone()["id"]
                    if stored:
                        db().execute("INSERT INTO homework_files(submission_id,stored_name,original_name,size) VALUES(?,?,?,?)",(submission_id,stored.name,filename,len(content)))
                    db().commit()
                except Exception:
                    db().rollback()
                    if stored: stored.unlink(missing_ok=True)
                    raise
                flash("Submission saved. Previous files remain attached; resubmission clears the earlier review.","success")
                return redirect(url_for("assignment_detail",assignment_id=assignment_id))
    if g.user["role"] in ("teacher", "admin"):
        if g.user['role']=='admin': submissions=db().execute("SELECT s.*,u.name AS student FROM submissions s JOIN users u ON u.id=s.student_id WHERE assignment_id=? ORDER BY s.submitted_at DESC",(assignment_id,)).fetchall()
        else: submissions=db().execute("SELECT s.*,u.name AS student FROM submissions s JOIN users u ON u.id=s.student_id JOIN teacher_students ts ON ts.student_id=s.student_id AND ts.teacher_id=? WHERE assignment_id=? ORDER BY s.submitted_at DESC",(g.user['id'],assignment_id)).fetchall()
        files=db().execute("SELECT f.* FROM homework_files f JOIN submissions s ON s.id=f.submission_id WHERE s.assignment_id=? ORDER BY f.uploaded_at",(assignment_id,)).fetchall()
        return render_template("assignment_detail.html", assignment=a, submissions=submissions, files=files)
    submission=db().execute("SELECT * FROM submissions WHERE assignment_id=? AND student_id=?",(assignment_id,g.user["id"])).fetchone()
    files=db().execute("SELECT * FROM homework_files WHERE submission_id=? ORDER BY uploaded_at",(submission["id"],)).fetchall() if submission else []
    return render_template("assignment_detail.html", assignment=a, submission=submission, files=files)

@app.get("/homework/<int:file_id>")
@login_required
def download_homework(file_id):
    item=db().execute("SELECT f.*,s.student_id,a.created_by,ac.course_id FROM homework_files f JOIN submissions s ON s.id=f.submission_id JOIN assignments a ON a.id=s.assignment_id JOIN assignment_courses ac ON ac.assignment_id=a.id WHERE f.id=?",(file_id,)).fetchone()
    if not item or (g.user["role"] not in ("teacher", "admin") and item["student_id"] != g.user["id"]): abort(404)
    if not can_access(db(),item['course_id']): abort(404)
    if g.user['role']=='teacher' and (item['created_by']!=g.user['id'] or not db().execute('SELECT 1 FROM teacher_students WHERE teacher_id=? AND student_id=?',(g.user['id'],item['student_id'])).fetchone()): abort(404)
    folder=(BASE / "homework_uploads").resolve()
    path=(folder / item["stored_name"]).resolve()
    if path.parent != folder or not path.is_file(): abort(404)
    response=send_file(path,as_attachment=True,download_name=item["original_name"],mimetype="application/octet-stream")
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Cache-Control"]="private, no-store"
    return response

@app.get("/editor")
@login_required
def editor():
    return render_template("editor.html")

@app.post("/submissions/<int:submission_id>/review")
@teacher_required
def review_submission(submission_id):
    sub=db().execute("SELECT * FROM submissions WHERE id=?",(submission_id,)).fetchone()
    if not sub: abort(404)
    course=db().execute('SELECT course_id FROM assignment_courses WHERE assignment_id=?',(sub['assignment_id'],)).fetchone()
    if not course or not can_access(db(),course['course_id']): abort(404)
    if g.user['role']=='teacher' and not db().execute('SELECT 1 FROM teacher_students ts JOIN assignments a ON a.id=? AND a.created_by=ts.teacher_id WHERE ts.teacher_id=? AND ts.student_id=?',(sub['assignment_id'],g.user['id'],sub['student_id'])).fetchone(): abort(404)
    raw=request.form.get("score","").strip();feedback=clean_html(request.form.get("feedback","").strip())
    try: score=int(raw) if raw else None
    except ValueError: score=-1
    if (score is not None and not 0<=score<=100) or len(feedback)>10000: flash("Use a score from 0 to 100 and feedback under 10,000 characters.","error")
    else:
        db().execute("UPDATE submissions SET score=?,feedback=? WHERE id=?",(score,feedback or None,submission_id));db().commit();flash("Review saved.","success")
    return redirect(url_for("assignment_detail",assignment_id=sub["assignment_id"]))

@app.post("/progress/<int:chapter>")
@python_course_required
def mark_complete(chapter):
    if g.user["role"] != "student" or chapter not in range(1,9): abort(403)
    db().execute("INSERT OR IGNORE INTO progress(user_id,chapter) VALUES(?,?)",(g.user["id"],chapter));db().commit();flash("Chapter marked complete.","success")
    return redirect(url_for("dashboard"))

PRESENTATION = Path(__file__).resolve().parent / "Python Introduction - Presentation.html"

SECTIONS = [
    ("Python fundamentals", ["Introduction to Python Development", "Variables, Data Types and Operators", "Conditional Statements and Loops", "Python Data Structures", "Functions and Modular Programming", "Object-Oriented Programming", "File Handling, Exceptions and Python Environment"]),
    ("Frontend development", ["HTML5 Fundamentals", "CSS3 and Tailwind CSS", "JavaScript Fundamentals"]),
    ("Backend development", ["Flask Framework", "FastAPI Framework", "REST API Development and Integration", "Authentication and Backend Security"]),
    ("Databases", ["SQL and Database Fundamentals", "SQLite, SQLAlchemy and Database Integration"]),
    ("AI & LLM fundamentals", ["Introduction to Artificial Intelligence", "OpenAI API and AI Integration with Python", "Prompt Engineering and AI Application Design"]),
    ("Advanced AI applications", ["AI Embeddings and Semantic Search", "Document Processing and RAG Architecture", "LangChain Framework", "AI Chatbots and Conversational Applications"]),
    ("AI agents & automation", ["Introduction to AI Agents", "LangGraph and Agent Workflows", "AI Automation and External API Integration", "Multi-Agent Systems and Advanced AI Workflows"]),
    ("Integration & deployment", ["Integrating Frontend, Backend and AI", "Testing, Security and Optimization", "Linux, Docker and Production Deployment"]),
]

@app.get("/")
@python_course_required
def home():
    sections = []
    number = 0
    for title, names in SECTIONS:
        lessons = []
        for name in names:
            number += 1
            lessons.append({"number": number, "name": name, "available": number <= 8})
        sections.append({"title": title, "lessons": lessons})
    chapter = request.args.get("chapter", default=1, type=int)
    if chapter not in range(1, 9):
        chapter = 1
    tool = request.args.get("tool") == "1"
    game = chapter in (1, 7) and request.args.get("game") == "1"
    names = ["Introduction to Python", "Variables, Data Types and Operators", "Conditional Statements and Loops"] + [CHAPTERS[i][0] for i in range(4,9)]
    title = ("Build a Mini Racing Game" if chapter == 1 else "Build an Arcade Dodge Game") if game else names[chapter - 1]
    frame_url = ("/tool" if chapter == 1 else f"/chapter-tool/{chapter}") if tool else ("/presentation" if chapter == 1 else f"/chapter/{chapter}")
    if game:
        frame_url = "/chapter-one-game" if chapter == 1 else "/fundamentals-game"
    timeline=db().execute("SELECT t.quantity,t.unit FROM course_timelines ct JOIN timeline_options t ON t.id=ct.timeline_id WHERE ct.course_id=1").fetchone()
    return render_template("course.html", sections=sections, selected=chapter, tool=tool, game=game, title=title, frame_url=frame_url, timeline=timeline)

@app.get("/thank-you")
@login_required
def thank_you():
    chapter = request.args.get("chapter", default=1, type=int)
    if chapter not in range(1, 9):
        chapter = 1
    titles = ["Introduction to Python", "Variables, Data Types and Operators", "Conditional Statements and Loops"] + [CHAPTERS[i][0] for i in range(4,9)]
    return render_template("thank_you.html", chapter=chapter, title=titles[chapter - 1])

@app.get("/chapter/<int:number>")
@python_course_required
def chapter(number):
    if number in CHAPTERS:
        title, slides = CHAPTERS[number]
        supplement_ids = {4:[21, 25, 26, 27, 28, 29, 30], 5:[10, 17, 18], 6:[14, 15], 7:[11, 12, 13, 16, 19, 20, 22, 23, 24, 31]}
        supplements = [GROUPS[i] for i in supplement_ids.get(number,[])]
        return render_template("extended_chapter.html", number=number, title=title, slides=slides, supplements=supplements)
    if number not in (2, 3):
        return "Chapter not found", 404
    return render_template("chapters.html", number=number)

@app.get("/chapter-tool/<int:number>")
@python_course_required
def chapter_tool(number):
    if number == 8:
        return render_template("html_course_tool.html")
    if number in CHAPTERS:
        return render_template("extended_tool.html", number=number)
    if number not in (2, 3):
        return "Tool not found", 404
    return render_template("chapter_tool.html", number=number)

@app.get("/fundamentals-game")
@python_course_required
def fundamentals_game():
    return render_template("fundamentals_game.html")

@app.get("/chapter-one-game")
@python_course_required
def chapter_one_game():
    return render_template("chapter_one_game.html")

@app.get("/tool")
@python_course_required
def tool():
    return render_template("tool.html")

@app.get("/presentation")
@python_course_required
def presentation():
    return send_file(PRESENTATION, mimetype="text/html")

from timeline_features import init_timeline_tables, register_timeline_routes
from course_type_features import init_course_type_tables, register_course_type_routes
from course_library import init_course_library, register_course_library, can_access
from github_features import init_github_tables, register_github_routes
from content_features import init_content_tables, register_content, clean_html
from mail_features import init_mail_tables, register_mail_routes
from admin_features import init_admin_tables, register_admin_routes
from security_features import init_security_tables, security_record, record_failure, clear_failures, complete_login, register_security_routes
import time
init_db()
register_security_routes(app, db, login_required, auth_version)
from management import setup as setup_management
setup_management(app, db, login_required, teacher_required, admin_required)
register_admin_routes(app, db, admin_required)
register_mail_routes(app, db, admin_required)
register_content(app, db, login_required, teacher_required, admin_required)
register_github_routes(app, db, admin_required)
register_timeline_routes(app, db, admin_required)
register_course_type_routes(app, db, admin_required)
register_course_library(app, db, login_required, admin_required)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=3090, debug=False)
