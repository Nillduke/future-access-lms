"""Reusable course types and batch scheduling details."""
from datetime import date, datetime
from zoneinfo import ZoneInfo
from flask import abort, flash, redirect, render_template, request, url_for
from database import IntegrityErrors

DEFAULT_TYPES = ("Weekday", "Weekend")

def init_course_type_tables(db, mysql, seed=True):
    if mysql:
        existed=db.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='course_type_options'").fetchone()[0]
        db.execute("CREATE TABLE IF NOT EXISTS course_type_options (id INT AUTO_INCREMENT PRIMARY KEY, name VARCHAR(80) NOT NULL UNIQUE, active INT NOT NULL DEFAULT 1) ENGINE=InnoDB")
        db.execute("CREATE TABLE IF NOT EXISTS course_types (course_id INT PRIMARY KEY, type_id INT NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id), FOREIGN KEY(type_id) REFERENCES course_type_options(id)) ENGINE=InnoDB")
        db.execute("CREATE TABLE IF NOT EXISTS batch_details (batch_id INT PRIMARY KEY, type_id INT, start_date VARCHAR(10), FOREIGN KEY(batch_id) REFERENCES batches(id), FOREIGN KEY(type_id) REFERENCES course_type_options(id)) ENGINE=InnoDB")
    else:
        existed=db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='course_type_options'").fetchone()[0]
        db.execute("CREATE TABLE IF NOT EXISTS course_type_options (id INTEGER PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, active INTEGER NOT NULL DEFAULT 1)")
        db.execute("CREATE TABLE IF NOT EXISTS course_types (course_id INTEGER PRIMARY KEY REFERENCES courses(id), type_id INTEGER NOT NULL REFERENCES course_type_options(id))")
        db.execute("CREATE TABLE IF NOT EXISTS batch_details (batch_id INTEGER PRIMARY KEY REFERENCES batches(id), type_id INTEGER REFERENCES course_type_options(id), start_date TEXT)")
    if seed and not existed:
        for name in DEFAULT_TYPES: db.execute('INSERT INTO course_type_options(name) VALUES(?)',(name,))
    db.commit()

def valid_date(value):
    try: return len(value)==10 and date.fromisoformat(value).isoformat()==value
    except (ValueError, TypeError): return False

def batch_status(value):
    if not value or not valid_date(value): return 'Not scheduled'
    return 'Upcoming' if date.fromisoformat(value)>datetime.now(ZoneInfo('Asia/Kolkata')).date() else 'Ongoing'

def register_course_type_routes(app, db, admin_required):
    app.add_template_filter(batch_status, 'batch_status')
    @app.route('/admin/course-types', methods=['GET','POST'])
    @admin_required
    def manage_course_types():
        if request.method=='POST':
            action=request.form.get('action',''); type_id=request.form.get('type_id',type=int)
            if action in ('create','edit'):
                name=request.form.get('name','').strip()
                if not name or len(name)>80: flash('Enter a type name of up to 80 characters.','error')
                elif action=='edit' and not db().execute('SELECT id FROM course_type_options WHERE id=?',(type_id,)).fetchone(): abort(404)
                else:
                    try:
                        if action=='create': db().execute('INSERT INTO course_type_options(name) VALUES(?)',(name,))
                        else: db().execute('UPDATE course_type_options SET name=? WHERE id=?',(name,type_id))
                        db().commit();flash('Course type saved.','success')
                    except IntegrityErrors: db().rollback();flash('That course type already exists.','error')
            elif action in ('archive','restore'):
                if not db().execute('SELECT id FROM course_type_options WHERE id=?',(type_id,)).fetchone(): abort(404)
                db().execute('UPDATE course_type_options SET active=? WHERE id=?',(0 if action=='archive' else 1,type_id));db().commit();flash('Course type updated.','success')
            else: abort(400)
            return redirect(url_for('manage_course_types'))
        options=db().execute('SELECT t.*, (SELECT COUNT(*) FROM course_types c WHERE c.type_id=t.id) AS course_count, (SELECT COUNT(*) FROM batch_details b WHERE b.type_id=t.id) AS batch_count FROM course_type_options t ORDER BY t.active DESC,t.name').fetchall()
        return render_template('manage_course_types.html',options=options)
