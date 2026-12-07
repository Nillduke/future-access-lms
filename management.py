"""Course operations for the local Future Access LMS."""
import base64
import hashlib
import hmac
import time
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash
from content_features import clean_html
from course_type_features import valid_date

bp = Blueprint('management', __name__)

def setup(app, db, login_required, teacher_required, admin_required):
    @bp.route('/manage/course', methods=['GET','POST'])
    @admin_required
    def course():
        course = db().execute('SELECT * FROM courses WHERE id=1').fetchone()
        if request.method == 'POST':
            title = request.form.get('title','').strip()
            description = clean_html(request.form.get('description','').strip())
            if not title or len(title)>150 or len(description)>3000:
                flash('Enter a course title and a description under 3,000 characters.', 'error')
            else:
                db().execute('UPDATE courses SET title=?, description=? WHERE id=1',(title,description));db().commit()
                flash('Course details saved.', 'success');return redirect(url_for('management.course'))
        batches=db().execute('SELECT b.*, c.title AS course_title, d.start_date, d.type_id, t.name AS type_name, (SELECT count(*) FROM enrollments e WHERE e.batch_id=b.id) AS students FROM batches b JOIN courses c ON c.id=b.course_id LEFT JOIN batch_details d ON d.batch_id=b.id LEFT JOIN course_type_options t ON t.id=d.type_id ORDER BY b.id DESC').fetchall()
        courses=db().execute('SELECT id,title FROM courses ORDER BY title').fetchall()
        types=db().execute('SELECT * FROM course_type_options WHERE active=1 ORDER BY name').fetchall()
        return render_template('manage_course.html',course=course,batches=batches,courses=courses,types=types)

    @bp.post('/manage/batches')
    @admin_required
    def batch_create():
        name=request.form.get('name','').strip(); description=clean_html(request.form.get('description','').strip()); course_id=request.form.get('course_id',type=int); type_id=request.form.get('type_id',type=int); start_date=request.form.get('start_date','').strip()
        if not valid_date(start_date) or not type_id or not db().execute('SELECT id FROM course_type_options WHERE id=? AND active=1',(type_id,)).fetchone() or not name or len(name)>120 or len(description)>1000 or not db().execute('SELECT id FROM courses WHERE id=?',(course_id,)).fetchone(): flash('Enter a valid class name, description, course type and start date.','error')
        else:
            batch_id=db().execute('INSERT INTO batches(course_id,name,description) VALUES(?,?,?)',(course_id,name,description)).lastrowid
            db().execute('INSERT INTO batch_details(batch_id,type_id,start_date) VALUES(?,?,?)',(batch_id,type_id,start_date));db().commit();flash('Class created.','success')
        return redirect(url_for('management.course'))

    @bp.route('/manage/batches/<int:batch_id>',methods=['GET','POST'])
    @admin_required
    def batch_detail(batch_id):
        batch=db().execute('SELECT b.*,d.start_date,d.type_id,t.name AS type_name FROM batches b LEFT JOIN batch_details d ON d.batch_id=b.id LEFT JOIN course_type_options t ON t.id=d.type_id WHERE b.id=?',(batch_id,)).fetchone()
        if not batch: abort(404)
        if request.method=='POST':
            name=request.form.get('name','').strip();description=clean_html(request.form.get('description','').strip());type_id=request.form.get('type_id',type=int);start_date=request.form.get('start_date','').strip()
            valid_type=not type_id or db().execute('SELECT id FROM course_type_options WHERE id=? AND (active=1 OR id=?)',(type_id,batch['type_id'])).fetchone()
            if not name or len(name)>120 or len(description)>1000 or (start_date and not valid_date(start_date)) or not valid_type: flash('Enter a valid class name, description, course type and start date.','error')
            else:
                db().execute('UPDATE batches SET name=?,description=? WHERE id=?',(name,description,batch_id))
                db().execute('DELETE FROM batch_details WHERE batch_id=?',(batch_id,))
                db().execute('INSERT INTO batch_details(batch_id,type_id,start_date) VALUES(?,?,?)',(batch_id,type_id,start_date or None));db().commit();flash('Class updated.','success');return redirect(url_for('management.batch_detail',batch_id=batch_id))
        students=db().execute("SELECT u.id,u.name,u.username, EXISTS(SELECT 1 FROM enrollments e WHERE e.student_id=u.id AND e.batch_id=?) AS enrolled FROM users u WHERE u.role='student' ORDER BY u.name COLLATE NOCASE",(batch_id,)).fetchall()
        types=db().execute('SELECT * FROM course_type_options WHERE active=1 OR id=? ORDER BY name',(batch['type_id'],)).fetchall()
        return render_template('manage_batch.html',batch=batch,students=students,types=types)

    @bp.post('/manage/batches/<int:batch_id>/enrollment')
    @admin_required
    def enrollment(batch_id):
        student_id=request.form.get('student_id',type=int); action=request.form.get('action')
        if not db().execute('SELECT id FROM batches WHERE id=?',(batch_id,)).fetchone() or not db().execute("SELECT id FROM users WHERE id=? AND role='student'",(student_id,)).fetchone():abort(404)
        if action=='add':
            if not db().execute('SELECT 1 FROM course_memberships cm JOIN batches b ON b.course_id=cm.course_id WHERE b.id=? AND cm.user_id=?',(batch_id,student_id)).fetchone():
                flash('Assign the student to this course before enrolling them in its class.','error'); return redirect(url_for('management.batch_detail',batch_id=batch_id))
            db().execute('INSERT OR IGNORE INTO enrollments(batch_id,student_id) VALUES(?,?)',(batch_id,student_id))
        elif action=='remove': db().execute('DELETE FROM enrollments WHERE batch_id=? AND student_id=?',(batch_id,student_id))
        else:abort(400)
        db().commit();flash('Enrollment updated.','success');return redirect(url_for('management.batch_detail',batch_id=batch_id))

    @bp.route('/manage/students',methods=['GET','POST'])
    @admin_required
    def students():
        if request.method=='POST':
            name=request.form.get('name','').strip();username=request.form.get('username','').strip();password=request.form.get('password','')
            if not name or len(name)>100 or not username or len(username)>60 or not 8<=len(password)<=256: flash('Enter a name, username and password of at least 8 characters.','error')
            else:
                try:
                    db().execute("INSERT INTO users(name,username,password,role) VALUES(?,?,?,'student')",(name,username,generate_password_hash(password)));db().commit();flash('Student account created.','success');return redirect(url_for('management.students'))
                except Exception as exc:
                    from database import IntegrityErrors
                    if isinstance(exc,IntegrityErrors): flash('That username is already in use.','error')
                    else: raise
        students=db().execute("SELECT u.id,u.name,u.username,(SELECT COUNT(*) FROM enrollments e WHERE e.student_id=u.id) AS classes,(SELECT COUNT(*) FROM progress p WHERE p.user_id=u.id) AS chapters FROM users u WHERE u.role='student' ORDER BY u.name COLLATE NOCASE").fetchall()
        return render_template('manage_students.html',students=students)

    @bp.route('/manage/students/<int:student_id>',methods=['GET','POST'])
    @admin_required
    def student_detail(student_id):
        student=db().execute("SELECT id,name,username FROM users WHERE id=? AND role='student'",(student_id,)).fetchone()
        if not student: abort(404)
        if request.method=='POST':
            name=request.form.get('name','').strip();password=request.form.get('password','')
            if not name or len(name)>100 or (password and not 8<=len(password)<=256):
                flash('Enter a valid name and, if changing it, a password of at least 8 characters.','error')
            else:
                if password: db().execute('UPDATE users SET name=?,password=? WHERE id=?',(name,generate_password_hash(password),student_id))
                else: db().execute('UPDATE users SET name=? WHERE id=?',(name,student_id))
                db().commit();flash('Student account updated.','success');return redirect(url_for('management.student_detail',student_id=student_id))
        batches=db().execute('SELECT b.name FROM batches b JOIN enrollments e ON e.batch_id=b.id WHERE e.student_id=? ORDER BY b.name',(student_id,)).fetchall()
        progress=db().execute('SELECT chapter,completed_at FROM progress WHERE user_id=? ORDER BY chapter',(student_id,)).fetchall()
        submissions=db().execute('SELECT a.title,s.submitted_at,s.score FROM submissions s JOIN assignments a ON a.id=s.assignment_id WHERE s.student_id=? ORDER BY s.submitted_at DESC',(student_id,)).fetchall()
        return render_template('student_detail.html',student=student,batches=batches,progress=progress,submissions=submissions)

    @bp.route('/schedule',methods=['GET','POST'])
    @login_required
    def schedule():
        batches=db().execute('SELECT * FROM batches ORDER BY name COLLATE NOCASE').fetchall() if g.user['role']=='admin' else []
        if request.method=='POST':
            if g.user['role']!='admin': abort(403)
            title=request.form.get('title','').strip();kind=request.form.get('kind');description=clean_html(request.form.get('description','').strip());batch_id=request.form.get('batch_id',type=int);local=request.form.get('start','');tzname=request.form.get('timezone','').strip();duration=request.form.get('duration',type=int);provider=request.form.get('provider','manual');join_url=request.form.get('join_url','').strip()
            try:
                zone=ZoneInfo(tzname); naive=datetime.fromisoformat(local)
                if naive.tzinfo is not None: raise ValueError()
                aware=naive.replace(tzinfo=zone)
                # Reject nonexistent or ambiguous wall times rather than silently choosing an offset.
                if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)!=naive or aware.replace(fold=0).utcoffset()!=aware.replace(fold=1).utcoffset(): raise ValueError()
                utc=aware.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            except (ValueError,ZoneInfoNotFoundError):
                flash('Enter a valid, unambiguous date, time and IANA timezone.','error');return redirect(url_for('management.schedule'))
            if not title or len(title)>150 or len(description)>3000 or kind not in ('class','event','webinar') or not duration or not 1<=duration<=1440 or (batch_id and not db().execute('SELECT id FROM batches WHERE id=?',(batch_id,)).fetchone()) or provider not in ('manual','zoom'):
                flash('Check the title, type, duration and class.','error');return redirect(url_for('management.schedule'))
            parsed=urllib.parse.urlsplit(join_url)
            if provider=='manual' and join_url and (parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password):
                flash('Meeting links must be valid HTTPS URLs.','error');return redirect(url_for('management.schedule'))
            remote_id=None
            if provider=='zoom':
                if kind=='event': flash('Use a Zoom meeting or webinar, or choose a manual link for an event.','error');return redirect(url_for('management.schedule'))
                try: result=zoom_create(title,description,utc,duration,kind)
                except ZoomError as exc:
                    flash(str(exc),'error');return redirect(url_for('management.schedule'))
                remote_id=str(result.get('id',''));join_url=result.get('join_url','')
                if not remote_id or not valid_zoom_url(join_url): flash('Zoom returned an incomplete response. Check your Zoom account before retrying.','error');return redirect(url_for('management.schedule'))
            db().execute('INSERT INTO events(title,kind,description,batch_id,start_utc,timezone,duration,provider,join_url,zoom_id,created_by) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(title,kind,description,batch_id,utc,tzname,duration,provider,join_url or None,remote_id,g.user['id']));db().commit();flash('Session scheduled.','success');return redirect(url_for('management.schedule'))
        if g.user['role']=='admin':
            events=db().execute('SELECT ev.*, b.name AS batch_name FROM events ev LEFT JOIN batches b ON b.id=ev.batch_id ORDER BY ev.start_utc').fetchall()
        elif g.user['role']=='teacher':
            events=db().execute("SELECT ev.*, b.name AS batch_name FROM events ev LEFT JOIN batches b ON b.id=ev.batch_id WHERE ev.status='scheduled' AND (ev.batch_id IS NULL OR EXISTS(SELECT 1 FROM course_memberships cm WHERE cm.course_id=b.course_id AND cm.user_id=?)) ORDER BY ev.start_utc",(g.user['id'],)).fetchall()
        else:
            events=db().execute("SELECT ev.*,b.name AS batch_name FROM events ev LEFT JOIN batches b ON b.id=ev.batch_id WHERE ev.status='scheduled' AND (ev.batch_id IS NULL OR EXISTS(SELECT 1 FROM enrollments e WHERE e.batch_id=ev.batch_id AND e.student_id=?)) ORDER BY ev.start_utc",(g.user['id'],)).fetchall()
        return render_template('schedule.html',events=events,batches=batches,zoom_ready=zoom_configured())

    @bp.route('/manage/events/<int:event_id>/edit',methods=['GET','POST'])
    @admin_required
    def edit_event(event_id):
        event=db().execute('SELECT * FROM events WHERE id=?',(event_id,)).fetchone()
        if not event or event['status']!='scheduled': abort(404)
        batches=db().execute('SELECT * FROM batches ORDER BY name COLLATE NOCASE').fetchall()
        local_start=datetime.fromisoformat(event['start_utc'].replace('Z','+00:00')).astimezone(ZoneInfo(event['timezone'])).strftime('%Y-%m-%dT%H:%M')
        if request.method=='POST':
            title=request.form.get('title','').strip();description=clean_html(request.form.get('description','').strip());batch_id=request.form.get('batch_id',type=int);duration=request.form.get('duration',type=int);tzname=request.form.get('timezone','').strip();join_url=request.form.get('join_url','').strip()
            try:
                zone=ZoneInfo(tzname);naive=datetime.fromisoformat(request.form.get('start',''))
                if naive.tzinfo is not None: raise ValueError()
                aware=naive.replace(tzinfo=zone)
                if aware.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)!=naive or aware.replace(fold=0).utcoffset()!=aware.replace(fold=1).utcoffset():raise ValueError()
                utc=aware.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            except (ValueError,ZoneInfoNotFoundError):
                flash('Enter a valid, unambiguous date, time and IANA timezone.','error');return redirect(url_for('management.edit_event',event_id=event_id))
            if not title or len(title)>150 or len(description)>3000 or not duration or not 1<=duration<=1440 or (batch_id and not db().execute('SELECT id FROM batches WHERE id=?',(batch_id,)).fetchone()):
                flash('Check the title, description, duration and class.','error');return redirect(url_for('management.edit_event',event_id=event_id))
            if event['provider']=='manual':
                parsed=urllib.parse.urlsplit(join_url)
                if join_url and (parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password):
                    flash('Meeting links must be valid HTTPS URLs.','error');return redirect(url_for('management.edit_event',event_id=event_id))
            else:
                join_url=event['join_url']
                try: zoom_call(('webinars/' if event['kind']=='webinar' else 'meetings/')+urllib.parse.quote(event['zoom_id'],safe=''),'PATCH',{'topic':title,'agenda':description,'start_time':utc,'duration':duration,'timezone':'UTC'})
                except ZoomError as exc:
                    flash(str(exc),'error');return redirect(url_for('management.edit_event',event_id=event_id))
            db().execute('UPDATE events SET title=?,description=?,batch_id=?,start_utc=?,timezone=?,duration=?,join_url=? WHERE id=?',(title,description,batch_id,utc,tzname,duration,join_url or None,event_id));db().commit();flash('Session updated.','success');return redirect(url_for('management.schedule'))
        return render_template('edit_event.html',event=event,batches=batches,local_start=local_start)

    @bp.post('/manage/events/<int:event_id>/cancel')
    @admin_required
    def cancel_event(event_id):
        event=db().execute('SELECT * FROM events WHERE id=?',(event_id,)).fetchone()
        if not event: abort(404)
        if event['status'] == 'cancelled': return redirect(url_for('management.schedule'))
        if event['provider']=='zoom':
            try: zoom_session_request(event['zoom_id'],event['kind'],'DELETE')
            except ZoomError as exc:
                flash(str(exc),'error');return redirect(url_for('management.schedule'))
        db().execute("UPDATE events SET status='cancelled' WHERE id=?",(event_id,));db().commit();flash('Session cancelled.','success');return redirect(url_for('management.schedule'))

    @bp.post('/manage/events/<int:event_id>/start')
    @admin_required
    def start_event(event_id):
        event=db().execute('SELECT * FROM events WHERE id=?',(event_id,)).fetchone()
        if not event or event['status']!='scheduled' or event['provider']!='zoom': abort(404)
        try:
            result=zoom_session_request(event['zoom_id'],event['kind'],'GET')
            start_url=result.get('start_url','')
            if not valid_zoom_url(start_url): raise ZoomError('Zoom did not return a valid host start link.')
            return redirect(start_url)
        except ZoomError as exc:
            flash(str(exc),'error');return redirect(url_for('management.schedule'))

    def accessible_zoom_event(event_id):
        event=db().execute('SELECT * FROM events WHERE id=? AND status="scheduled" AND provider="zoom"',(event_id,)).fetchone()
        if not event: abort(404)
        if g.user['role']=='student' and event['batch_id'] is not None and not db().execute('SELECT 1 FROM enrollments WHERE batch_id=? AND student_id=?',(event['batch_id'],g.user['id'])).fetchone(): abort(404)
        if g.user['role']=='teacher' and event['batch_id'] is not None and not db().execute('SELECT 1 FROM batches b JOIN course_memberships cm ON cm.course_id=b.course_id WHERE b.id=? AND cm.user_id=?',(event['batch_id'],g.user['id'])).fetchone(): abort(404)
        return event

    @bp.get('/meetings/<int:event_id>')
    @login_required
    def meeting_view(event_id):
        event=accessible_zoom_event(event_id)
        host=request.args.get('host')=='1'
        if host and g.user['role'] not in ('teacher','admin'): abort(403)
        ready=zoom_configured() and bool(os.environ.get('ZOOM_SDK_CLIENT_ID')) and bool(os.environ.get('ZOOM_SDK_CLIENT_SECRET'))
        response=app.make_response(render_template('zoom_meeting.html',event=event,host=host,ready=ready))
        response.headers['Cache-Control']='no-store'
        response.headers['Referrer-Policy']='no-referrer'
        return response

    @bp.post('/meetings/<int:event_id>/authorization')
    @login_required
    def meeting_authorization(event_id):
        event=accessible_zoom_event(event_id)
        host=request.form.get('host')=='1'
        if host and g.user['role'] not in ('teacher','admin'): abort(403)
        sdk_key=os.environ.get('ZOOM_SDK_CLIENT_ID','');sdk_secret=os.environ.get('ZOOM_SDK_CLIENT_SECRET','')
        if not sdk_key or not sdk_secret or not zoom_configured():
            return jsonify(error='Zoom API and Meeting SDK credentials are not configured on the server.'),503
        if not event['zoom_id'] or not event['zoom_id'].isdigit(): abort(400)
        email=request.form.get('email','').strip()
        if event['kind']=='webinar' and (not email or '@' not in email or len(email)>254):
            return jsonify(error='Enter your email address to join a webinar.'),400
        try:
            details=zoom_session_request(event['zoom_id'],event['kind'],'GET')
            settings=details.get('settings') or {}
            if settings.get('approval_type') in (0,1):
                return jsonify(error='This session requires Zoom registration, which is not yet supported in the in-app view.'),409
            zak=''
            if host:
                host_id=urllib.parse.quote(os.environ['ZOOM_HOST_ID'],safe='')
                zak=zoom_call('users/'+host_id+'/token?type=zak','GET').get('token','')
                if not zak: raise ZoomError('Zoom did not return a host authorization token.')
            token=meeting_sdk_signature(sdk_key,sdk_secret,event['zoom_id'],1 if host else 0)
            response=jsonify(signature=token,meetingNumber=event['zoom_id'],password=details.get('password') or '',userName=g.user['name'],userEmail=email,zak=zak)
            response.headers['Cache-Control']='no-store'
            return response
        except ZoomError as exc:
            return jsonify(error=str(exc)),502

    @bp.get('/api/v1/course')
    @login_required
    def api_course():
        course=db().execute('SELECT id,title,description FROM courses WHERE id=1').fetchone()
        return jsonify(dict(course),available_chapters=7)

    @bp.get('/api/v1/schedule')
    @login_required
    def api_schedule():
        if g.user['role']=='admin': rows=db().execute('SELECT id,title,kind,start_utc,timezone,duration,status,batch_id FROM events ORDER BY start_utc').fetchall()
        elif g.user['role']=='teacher': rows=db().execute("SELECT ev.id,ev.title,ev.kind,ev.start_utc,ev.timezone,ev.duration,ev.status,ev.batch_id FROM events ev LEFT JOIN batches b ON b.id=ev.batch_id WHERE ev.status='scheduled' AND (ev.batch_id IS NULL OR EXISTS(SELECT 1 FROM course_memberships cm WHERE cm.course_id=b.course_id AND cm.user_id=?)) ORDER BY ev.start_utc",(g.user['id'],)).fetchall()
        else: rows=db().execute("SELECT id,title,kind,start_utc,timezone,duration,status,batch_id FROM events ev WHERE status='scheduled' AND (batch_id IS NULL OR EXISTS(SELECT 1 FROM enrollments e WHERE e.batch_id=ev.batch_id AND e.student_id=?)) ORDER BY start_utc",(g.user['id'],)).fetchall()
        return jsonify(events=[dict(row) for row in rows])

    @bp.get('/api/v1/assignments')
    @login_required
    def api_assignments():
        if g.user['role']=='admin':
            rows=db().execute('SELECT id,title,description,chapter,due_date FROM assignments ORDER BY id DESC').fetchall()
        elif g.user['role']=='teacher':
            rows=db().execute('SELECT id,title,description,chapter,due_date FROM assignments a WHERE created_by=? AND EXISTS(SELECT 1 FROM assignment_courses ac JOIN course_memberships cm ON cm.course_id=ac.course_id WHERE ac.assignment_id=a.id AND cm.user_id=a.created_by) ORDER BY id DESC',(g.user['id'],)).fetchall()
        else:
            rows=db().execute("SELECT a.id,a.title,a.description,a.chapter,a.due_date,s.submitted_at,s.score,s.feedback FROM assignments a LEFT JOIN submissions s ON s.assignment_id=a.id AND s.student_id=? WHERE EXISTS (SELECT 1 FROM assignment_courses ac JOIN course_memberships cm ON cm.course_id=ac.course_id WHERE ac.assignment_id=a.id AND cm.user_id=?) AND (EXISTS (SELECT 1 FROM admin_users ad WHERE ad.user_id=a.created_by) OR EXISTS (SELECT 1 FROM teacher_students ts WHERE ts.teacher_id=a.created_by AND ts.student_id=?)) ORDER BY a.id DESC",(g.user['id'],g.user['id'],g.user['id'])).fetchall()
        return jsonify(assignments=[dict(row) for row in rows])

    @bp.get('/api/v1/progress')
    @login_required
    def api_progress():
        rows=db().execute('SELECT chapter,completed_at FROM progress WHERE user_id=? ORDER BY chapter',(g.user['id'],)).fetchall()
        return jsonify(progress=[dict(row) for row in rows])

    @bp.get('/api/v1/students')
    @admin_required
    def api_students():
        rows=db().execute("SELECT id,name,username FROM users WHERE role='student' ORDER BY name COLLATE NOCASE").fetchall()
        return jsonify(students=[dict(row) for row in rows])

    @app.template_filter('event_time')
    def event_time(value,zone):
        try:return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(ZoneInfo(zone)).strftime('%d %b %Y, %I:%M %p')+' ('+zone+')'
        except (ValueError,ZoneInfoNotFoundError):return value+' UTC'
    app.register_blueprint(bp)

class ZoomError(Exception): pass

def zoom_configured():
    return all(os.environ.get(k) for k in ('ZOOM_ACCOUNT_ID','ZOOM_CLIENT_ID','ZOOM_CLIENT_SECRET','ZOOM_HOST_ID'))

def valid_zoom_url(url):
    parsed=urllib.parse.urlsplit(url)
    host=(parsed.hostname or '').lower()
    return parsed.scheme=='https' and not parsed.username and not parsed.password and (host=='zoom.us' or host.endswith('.zoom.us'))

def zoom_token():
    if not zoom_configured():raise ZoomError('Zoom is not configured. Ask the administrator to set the server environment variables.')
    auth=base64.b64encode((os.environ['ZOOM_CLIENT_ID']+':'+os.environ['ZOOM_CLIENT_SECRET']).encode()).decode()
    body=urllib.parse.urlencode({'grant_type':'account_credentials','account_id':os.environ['ZOOM_ACCOUNT_ID']}).encode()
    req=urllib.request.Request('https://zoom.us/oauth/token',data=body,headers={'Authorization':'Basic '+auth,'Content-Type':'application/x-www-form-urlencoded'},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=15) as response:return json.load(response)['access_token']
    except (urllib.error.URLError,ValueError,KeyError,TimeoutError):
        raise ZoomError('Zoom authorization failed. Check the server credentials and app activation.')

def zoom_call(path,method='GET',payload=None):
    token=zoom_token()
    data=json.dumps(payload).encode() if payload is not None else None
    req=urllib.request.Request('https://api.zoom.us/v2/'+path,data=data,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method=method)
    try:
        with urllib.request.urlopen(req,timeout=15) as response:
            raw=response.read()
            return json.loads(raw) if raw else {}
    except (urllib.error.URLError,ValueError,KeyError,TimeoutError):
        raise ZoomError('Zoom could not complete the request. Check permissions and licensing, and verify Zoom before retrying.')

def zoom_create(title,description,start,duration,kind):
    host=urllib.parse.quote(os.environ.get('ZOOM_HOST_ID',''),safe='')
    endpoint='webinars' if kind=='webinar' else 'meetings'
    payload={'topic':title,'agenda':description,'type':5 if kind=='webinar' else 2,'start_time':start,'duration':duration,'timezone':'UTC'}
    return zoom_call('users/'+host+'/'+endpoint,'POST',payload)

def zoom_session_request(zoom_id,kind,method):
    endpoint='webinars' if kind=='webinar' else 'meetings'
    return zoom_call(endpoint+'/'+urllib.parse.quote(zoom_id,safe=''),method)


def meeting_sdk_signature(key,secret,meeting_number,role):
    def b64(value):return base64.urlsafe_b64encode(value).rstrip(b'=').decode('ascii')
    now=int(time.time())-30
    header=b64(json.dumps({'alg':'HS256','typ':'JWT'},separators=(',',':')).encode())
    payload=b64(json.dumps({'appKey':key,'mn':str(meeting_number),'role':role,'iat':now,'exp':now+7200,'tokenExp':now+7200},separators=(',',':')).encode())
    body=(header+'.'+payload).encode('ascii')
    signature=b64(hmac.new(secret.encode(),body,hashlib.sha256).digest())
    return header+'.'+payload+'.'+signature
