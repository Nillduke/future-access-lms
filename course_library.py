"""Course-specific lessons and links for assignments."""
from flask import abort, flash, g, redirect, render_template, request, url_for
from content_features import clean_html

def init_course_library(db, mysql, migrate=True):
    pk='INT' if mysql else 'INTEGER'
    existed=db.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='assignment_courses'" if mysql else "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='assignment_courses'").fetchone()[0]
    db.execute(f'CREATE TABLE IF NOT EXISTS assignment_courses (assignment_id {pk} PRIMARY KEY, course_id {pk} NOT NULL, FOREIGN KEY(assignment_id) REFERENCES assignments(id), FOREIGN KEY(course_id) REFERENCES courses(id))')
    db.execute(f'CREATE TABLE IF NOT EXISTS course_lessons (course_id {pk} NOT NULL, number {pk} NOT NULL, title VARCHAR(150) NOT NULL, content TEXT NOT NULL, PRIMARY KEY(course_id,number), FOREIGN KEY(course_id) REFERENCES courses(id))')
    db.execute(f'CREATE TABLE IF NOT EXISTS course_lesson_progress (course_id {pk} NOT NULL, number {pk} NOT NULL, user_id {pk} NOT NULL, completed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(course_id,number,user_id), FOREIGN KEY(course_id,number) REFERENCES course_lessons(course_id,number), FOREIGN KEY(user_id) REFERENCES users(id))')
    if migrate and not existed: db.execute('INSERT OR IGNORE INTO assignment_courses(assignment_id,course_id) SELECT id,1 FROM assignments')
    db.commit()

def can_access(db, course_id):
    return g.user['role']=='admin' or bool(db.execute('SELECT 1 FROM course_memberships WHERE course_id=? AND user_id=?',(course_id,g.user['id'])).fetchone())

def register_course_library(app, db, login_required, admin_required):
    @app.route('/courses/<int:course_id>', methods=['GET'])
    @login_required
    def course_library(course_id):
        course=db().execute('SELECT * FROM courses WHERE id=?',(course_id,)).fetchone()
        if not course: abort(404)
        if not can_access(db(),course_id): abort(403)
        if course_id==1:return redirect(url_for('home'))
        lessons=db().execute('SELECT * FROM course_lessons WHERE course_id=? ORDER BY number',(course_id,)).fetchall()
        completed={r['number'] for r in db().execute('SELECT number FROM course_lesson_progress WHERE course_id=? AND user_id=?',(course_id,g.user['id'])).fetchall()}
        return render_template('course_library.html',course=course,lessons=lessons,completed=completed)

    @app.post('/courses/<int:course_id>/lessons/<int:number>/complete')
    @login_required
    def complete_course_lesson(course_id,number):
        if g.user['role']!='student' or not can_access(db(),course_id): abort(403)
        if not db().execute('SELECT 1 FROM course_lessons WHERE course_id=? AND number=?',(course_id,number)).fetchone(): abort(404)
        db().execute('INSERT OR IGNORE INTO course_lesson_progress(course_id,number,user_id) VALUES(?,?,?)',(course_id,number,g.user['id']));db().commit();flash('Chapter marked complete.','success')
        return redirect(url_for('course_library',course_id=course_id))

    @app.route('/admin/courses/<int:course_id>/lessons', methods=['GET','POST'])
    @admin_required
    def manage_lessons(course_id):
        course=db().execute('SELECT * FROM courses WHERE id=?',(course_id,)).fetchone()
        if not course: abort(404)
        if course_id==1: flash('The original Python chapters use the existing presentation.','error');return redirect(url_for('admin_panel'))
        if request.method=='POST':
            number=request.form.get('number',type=int);title=request.form.get('title','').strip();content=clean_html(request.form.get('content','').strip())
            if not number or not 1<=number<=999 or not title or len(title)>150 or not content or len(content)>60000:
                flash('Enter a chapter number, title and lesson content.','error')
            else:
                row=db().execute('SELECT 1 FROM course_lessons WHERE course_id=? AND number=?',(course_id,number)).fetchone()
                if row:db().execute('UPDATE course_lessons SET title=?,content=? WHERE course_id=? AND number=?',(title,content,course_id,number))
                else:db().execute('INSERT INTO course_lessons(course_id,number,title,content) VALUES(?,?,?,?)',(course_id,number,title,content))
                db().commit();flash('Lesson saved.','success');return redirect(url_for('manage_lessons',course_id=course_id))
        lessons=db().execute('SELECT * FROM course_lessons WHERE course_id=? ORDER BY number',(course_id,)).fetchall()
        return render_template('manage_lessons.html',course=course,lessons=lessons)
