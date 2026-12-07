"""Administrator-owned course, people and assignment management."""
from flask import abort, flash, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash
from database import IntegrityErrors
from content_features import clean_html, save_image, ROOT

def init_admin_tables(db, mysql):
    if mysql:
        existed=db.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='admin_users'").fetchone()[0]
        db.execute('CREATE TABLE IF NOT EXISTS admin_users (user_id INT PRIMARY KEY, FOREIGN KEY(user_id) REFERENCES users(id)) ENGINE=InnoDB')
        db.execute('CREATE TABLE IF NOT EXISTS course_memberships (course_id INT NOT NULL, user_id INT NOT NULL, PRIMARY KEY(course_id,user_id), FOREIGN KEY(course_id) REFERENCES courses(id), FOREIGN KEY(user_id) REFERENCES users(id)) ENGINE=InnoDB')
        db.execute('CREATE TABLE IF NOT EXISTS teacher_students (teacher_id INT NOT NULL, student_id INT NOT NULL, PRIMARY KEY(teacher_id,student_id), FOREIGN KEY(teacher_id) REFERENCES users(id), FOREIGN KEY(student_id) REFERENCES users(id)) ENGINE=InnoDB')
    else:
        existed=db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='admin_users'").fetchone()[0]
        db.execute('CREATE TABLE IF NOT EXISTS admin_users (user_id INTEGER PRIMARY KEY REFERENCES users(id))')
        db.execute('CREATE TABLE IF NOT EXISTS course_memberships (course_id INTEGER NOT NULL REFERENCES courses(id), user_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(course_id,user_id))')
        db.execute('CREATE TABLE IF NOT EXISTS teacher_students (teacher_id INTEGER NOT NULL REFERENCES users(id), student_id INTEGER NOT NULL REFERENCES users(id), PRIMARY KEY(teacher_id,student_id))')
    if not existed:
        first=db.execute("SELECT id FROM users WHERE role='teacher' ORDER BY id LIMIT 1").fetchone()
        if first: db.execute('INSERT INTO admin_users(user_id) VALUES(?)',(first['id'],))
        # Preserve access for accounts created before courses had explicit memberships.
        db.execute('INSERT OR IGNORE INTO course_memberships(course_id,user_id) SELECT 1,id FROM users')
    db.commit()

def register_admin_routes(app, db, admin_required):
    @app.route('/admin',methods=['GET','POST'])
    @admin_required
    def admin_panel():
        if request.method=='POST':
            action=request.form.get('action','')
            if action=='create_user':
                name=request.form.get('name','').strip();username=request.form.get('username','').strip();password=request.form.get('password','');role=request.form.get('role','')
                if not name or len(name)>100 or not username or len(username)>60 or not 8<=len(password)<=256 or role not in ('teacher','student'):
                    flash('Enter a valid name, username, role and password of at least eight characters.','error')
                else:
                    try:
                        db().execute('INSERT INTO users(name,username,password,role) VALUES(?,?,?,?)',(name,username,generate_password_hash(password),role));db().commit();flash('Account created.','success')
                    except IntegrityErrors: db().rollback();flash('That username is already in use.','error')
            elif action=='edit_course':
                course_id=request.form.get('course_id',type=int);title=request.form.get('title','').strip();description=clean_html(request.form.get('description','').strip());timeline_id=request.form.get('timeline_id',type=int);type_id=request.form.get('course_type_id',type=int)
                valid_timeline=not timeline_id or db().execute('SELECT id FROM timeline_options WHERE id=? AND (active=1 OR id IN (SELECT timeline_id FROM course_timelines WHERE course_id=?))',(timeline_id,course_id)).fetchone()
                valid_type=not type_id or db().execute('SELECT id FROM course_type_options WHERE id=? AND (active=1 OR id IN (SELECT type_id FROM course_types WHERE course_id=?))',(type_id,course_id)).fetchone()
                if not title or len(title)>150 or len(description)>3000 or not db().execute('SELECT id FROM courses WHERE id=?',(course_id,)).fetchone() or not valid_timeline or not valid_type: flash('Enter valid course details and select available timeline and type options.','error')
                else:
                    photo=request.files.get('feature_image');filename=None
                    try:
                        if photo and photo.filename: filename=save_image(photo)
                        db().execute('UPDATE courses SET title=?,description=? WHERE id=?',(title,description,course_id))
                        db().execute('DELETE FROM course_timelines WHERE course_id=?',(course_id,))
                        if timeline_id: db().execute('INSERT INTO course_timelines(course_id,timeline_id) VALUES(?,?)',(course_id,timeline_id))
                        db().execute('DELETE FROM course_types WHERE course_id=?',(course_id,))
                        if type_id: db().execute('INSERT INTO course_types(course_id,type_id) VALUES(?,?)',(course_id,type_id))
                        if filename:
                            db().execute('DELETE FROM course_media WHERE course_id=?',(course_id,));db().execute('INSERT INTO course_media(course_id,filename) VALUES(?,?)',(course_id,filename))
                        db().commit();flash('Course updated.','success')
                    except ValueError as exc: db().rollback();flash(str(exc),'error')
                    except Exception:
                        db().rollback()
                        if filename: (ROOT/filename).unlink(missing_ok=True)
                        raise
            elif action=='create_course':
                title=request.form.get('title','').strip();description=clean_html(request.form.get('description','').strip());timeline_id=request.form.get('timeline_id',type=int);type_id=request.form.get('course_type_id',type=int)
                if not title or len(title)>150 or len(description)>3000 or not timeline_id or not db().execute('SELECT id FROM timeline_options WHERE id=? AND active=1',(timeline_id,)).fetchone() or not type_id or not db().execute('SELECT id FROM course_type_options WHERE id=? AND active=1',(type_id,)).fetchone(): flash('Enter a course title and select an available timeline and course type.','error')
                else:
                    filename=None
                    try:
                        filename=save_image(request.files.get('feature_image'))
                        course_id=db().execute('INSERT INTO courses(title,description) VALUES(?,?)',(title,description)).lastrowid
                        db().execute('INSERT INTO course_media(course_id,filename) VALUES(?,?)',(course_id,filename));db().execute('INSERT INTO course_timelines(course_id,timeline_id) VALUES(?,?)',(course_id,timeline_id));db().execute('INSERT INTO course_types(course_id,type_id) VALUES(?,?)',(course_id,type_id));db().commit();flash('Course created. Add curriculum content separately.','success')
                    except ValueError as exc: db().rollback();flash(str(exc),'error')
                    except Exception:
                        db().rollback()
                        if filename: (ROOT/filename).unlink(missing_ok=True)
                        raise
            else: abort(400)
            return redirect(url_for('admin_panel'))
        courses=db().execute('SELECT c.*,m.filename AS feature_image,ct.timeline_id,t.quantity AS timeline_quantity,t.unit AS timeline_unit,ty.type_id, opt.name AS type_name FROM courses c LEFT JOIN course_media m ON m.course_id=c.id LEFT JOIN course_timelines ct ON ct.course_id=c.id LEFT JOIN timeline_options t ON t.id=ct.timeline_id LEFT JOIN course_types ty ON ty.course_id=c.id LEFT JOIN course_type_options opt ON opt.id=ty.type_id ORDER BY c.id').fetchall()
        timelines=db().execute('SELECT * FROM timeline_options ORDER BY active DESC,unit,quantity').fetchall()
        course_types=db().execute('SELECT * FROM course_type_options ORDER BY active DESC,name').fetchall()
        teachers=db().execute("SELECT u.id,u.name,u.username FROM users u LEFT JOIN admin_users a ON a.user_id=u.id WHERE u.role='teacher' AND a.user_id IS NULL ORDER BY u.name").fetchall()
        students=db().execute("SELECT id,name,username FROM users WHERE role='student' ORDER BY name").fetchall()
        memberships=db().execute('SELECT c.id AS course_id,c.title,u.id AS user_id,u.name,u.role FROM course_memberships m JOIN courses c ON c.id=m.course_id JOIN users u ON u.id=m.user_id WHERE u.id NOT IN (SELECT user_id FROM admin_users) ORDER BY c.title,u.name').fetchall()
        pairs=db().execute('SELECT t.id AS teacher_id,t.name AS teacher,s.id AS student_id,s.name AS student FROM teacher_students x JOIN users t ON t.id=x.teacher_id JOIN users s ON s.id=x.student_id ORDER BY t.name,s.name').fetchall()
        return render_template('admin.html',courses=courses,teachers=teachers,students=students,memberships=memberships,pairs=pairs,timelines=timelines,course_types=course_types)

    @app.route('/admin/people/<int:user_id>', methods=['GET','POST'])
    @admin_required
    def admin_person(user_id):
        person=db().execute("SELECT id,name,username,role FROM users WHERE id=? AND id NOT IN (SELECT user_id FROM admin_users)",(user_id,)).fetchone()
        if not person: abort(404)
        if request.method=='POST':
            name=request.form.get('name','').strip();password=request.form.get('password','')
            if not name or len(name)>100 or (password and not 8<=len(password)<=256): flash('Enter a valid name and optional password of at least eight characters.','error')
            else:
                if password: db().execute('UPDATE users SET name=?,password=? WHERE id=?',(name,generate_password_hash(password),user_id))
                else: db().execute('UPDATE users SET name=? WHERE id=?',(name,user_id))
                db().commit();flash('Account updated.','success');return redirect(url_for('admin_person',user_id=user_id))
        return render_template('admin_person.html',person=person)

    @app.post('/admin/course-membership')
    @admin_required
    def admin_membership():
        course=request.form.get('course_id',type=int); uid=request.form.get('user_id',type=int); action=request.form.get('action')
        if not db().execute('SELECT id FROM courses WHERE id=?',(course,)).fetchone() or not db().execute("SELECT id FROM users WHERE id=? AND role IN ('teacher','student') AND id NOT IN (SELECT user_id FROM admin_users)",(uid,)).fetchone(): abort(404)
        if action=='add': db().execute('INSERT OR IGNORE INTO course_memberships(course_id,user_id) VALUES(?,?)',(course,uid))
        elif action=='remove':
            db().execute('DELETE FROM enrollments WHERE student_id=? AND batch_id IN (SELECT id FROM batches WHERE course_id=?)',(uid,course))
            db().execute('DELETE FROM course_memberships WHERE course_id=? AND user_id=?',(course,uid))
        else: abort(400)
        db().commit();flash('Course assignment updated.','success');return redirect(url_for('admin_panel'))

    @app.post('/admin/teacher-student')
    @admin_required
    def admin_teacher_student():
        teacher=request.form.get('teacher_id',type=int);student=request.form.get('student_id',type=int);action=request.form.get('action')
        if not db().execute("SELECT id FROM users WHERE id=? AND role='teacher' AND id NOT IN (SELECT user_id FROM admin_users)",(teacher,)).fetchone() or not db().execute("SELECT id FROM users WHERE id=? AND role='student'",(student,)).fetchone(): abort(404)
        if action=='add': db().execute('INSERT OR IGNORE INTO teacher_students(teacher_id,student_id) VALUES(?,?)',(teacher,student))
        elif action=='remove': db().execute('DELETE FROM teacher_students WHERE teacher_id=? AND student_id=?',(teacher,student))
        else: abort(400)
        db().commit();flash('Teacher and student assignment updated.','success');return redirect(url_for('admin_panel'))
