"""Administrator-managed course timeline options."""
from flask import abort, flash, redirect, render_template, request, url_for
from database import IntegrityErrors

DEFAULTS = ((1,'month'),(2,'month'),(3,'month'),(6,'month'),(12,'month'))

def init_timeline_tables(db, mysql, seed=True):
    if mysql:
        existed=db.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name='timeline_options'").fetchone()[0]
        db.execute("CREATE TABLE IF NOT EXISTS timeline_options (id INT AUTO_INCREMENT PRIMARY KEY, quantity INT NOT NULL, unit VARCHAR(12) NOT NULL, active INT NOT NULL DEFAULT 1, UNIQUE KEY timeline_unique(quantity,unit)) ENGINE=InnoDB")
        db.execute("CREATE TABLE IF NOT EXISTS course_timelines (course_id INT PRIMARY KEY, timeline_id INT NOT NULL, FOREIGN KEY(course_id) REFERENCES courses(id), FOREIGN KEY(timeline_id) REFERENCES timeline_options(id)) ENGINE=InnoDB")
    else:
        existed=db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='timeline_options'").fetchone()[0]
        db.execute("CREATE TABLE IF NOT EXISTS timeline_options (id INTEGER PRIMARY KEY, quantity INTEGER NOT NULL, unit TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, UNIQUE(quantity,unit))")
        db.execute("CREATE TABLE IF NOT EXISTS course_timelines (course_id INTEGER PRIMARY KEY REFERENCES courses(id), timeline_id INTEGER NOT NULL REFERENCES timeline_options(id))")
    if seed and not existed:
        for qty,unit in DEFAULTS: db.execute('INSERT OR IGNORE INTO timeline_options(quantity,unit) VALUES(?,?)',(qty,unit))
    db.commit()

def register_timeline_routes(app,db,admin_required):
    @app.route('/admin/timelines',methods=['GET','POST'])
    @admin_required
    def manage_timelines():
        if request.method=='POST':
            action=request.form.get('action','')
            if action in ('create','edit'):
                quantity=request.form.get('quantity',type=int);unit=request.form.get('unit','');timeline_id=request.form.get('timeline_id',type=int)
                if not quantity or quantity<1 or quantity>120 or unit not in ('day','week','month','year'):
                    flash('Enter a duration between 1 and 120 and select a valid unit.','error')
                elif action=='edit' and not db().execute('SELECT id FROM timeline_options WHERE id=?',(timeline_id,)).fetchone(): abort(404)
                else:
                    try:
                        if action=='create':db().execute('INSERT INTO timeline_options(quantity,unit) VALUES(?,?)',(quantity,unit))
                        else:db().execute('UPDATE timeline_options SET quantity=?,unit=? WHERE id=?',(quantity,unit,timeline_id))
                        db().commit();flash('Timeline saved.','success')
                    except IntegrityErrors:db().rollback();flash('That duration already exists.','error')
            elif action in ('archive','restore'):
                timeline_id=request.form.get('timeline_id',type=int)
                if not db().execute('SELECT id FROM timeline_options WHERE id=?',(timeline_id,)).fetchone():abort(404)
                db().execute('UPDATE timeline_options SET active=? WHERE id=?',(0 if action=='archive' else 1,timeline_id));db().commit();flash('Timeline updated.','success')
            else:abort(400)
            return redirect(url_for('manage_timelines'))
        options=db().execute('SELECT t.*, (SELECT COUNT(*) FROM course_timelines ct WHERE ct.timeline_id=t.id) AS course_count FROM timeline_options t ORDER BY t.active DESC,t.unit,t.quantity').fetchall()
        return render_template('manage_timelines.html',options=options)
