"""Account security and authenticator-app two-factor authentication."""
import base64, hashlib, hmac, io, json, secrets, time
from flask import abort, current_app, flash, g, redirect, render_template, request, session, url_for, send_file
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from PIL import Image, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash
from cryptography.fernet import Fernet
import pyotp, qrcode

_db = None
_auth_version = None

def conn():
    return _db()

def init_security_tables(db, mysql):
    if mysql:
        sql = """CREATE TABLE IF NOT EXISTS account_security (user_id INT PRIMARY KEY, secret TEXT, pending_secret TEXT, pending_until BIGINT NOT NULL DEFAULT 0, last_step BIGINT NOT NULL DEFAULT -1, recovery_codes TEXT, failures INT NOT NULL DEFAULT 0, locked_until BIGINT NOT NULL DEFAULT 0, FOREIGN KEY(user_id) REFERENCES users(id)) ENGINE=InnoDB"""
    else:
        sql = """CREATE TABLE IF NOT EXISTS account_security (user_id INTEGER PRIMARY KEY REFERENCES users(id), secret TEXT, pending_secret TEXT, pending_until INTEGER NOT NULL DEFAULT 0, last_step INTEGER NOT NULL DEFAULT -1, recovery_codes TEXT, failures INTEGER NOT NULL DEFAULT 0, locked_until INTEGER NOT NULL DEFAULT 0)"""
    db.execute(sql)
    if mysql:
        db.execute("""CREATE TABLE IF NOT EXISTS user_profiles (user_id INT PRIMARY KEY, email VARCHAR(254) NOT NULL DEFAULT '', phone VARCHAR(40) NOT NULL DEFAULT '', timezone VARCHAR(100) NOT NULL DEFAULT 'Asia/Kolkata', bio VARCHAR(500) NOT NULL DEFAULT '', avatar MEDIUMBLOB, FOREIGN KEY(user_id) REFERENCES users(id)) ENGINE=InnoDB""")
    else:
        db.execute("""CREATE TABLE IF NOT EXISTS user_profiles (user_id INTEGER PRIMARY KEY REFERENCES users(id), email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata', bio TEXT NOT NULL DEFAULT '', avatar BLOB)""")
    db.commit()

def security_record(uid):
    c=conn(); c.execute('INSERT OR IGNORE INTO account_security(user_id) VALUES(?)',(uid,)); c.commit()
    return c.execute('SELECT * FROM account_security WHERE user_id=?',(uid,)).fetchone()

def record_failure(uid):
    c=conn(); c.execute('UPDATE account_security SET locked_until=CASE WHEN failures+1>=5 THEN ? ELSE locked_until END, failures=failures+1 WHERE user_id=?',(int(time.time())+300,uid)); c.commit()

def clear_failures(uid):
    c=conn(); c.execute('UPDATE account_security SET failures=0,locked_until=0 WHERE user_id=?',(uid,)); c.commit()

def cipher():
    key=base64.urlsafe_b64encode(hashlib.sha256(('2fa-encryption:'+current_app.secret_key).encode()).digest())
    return Fernet(key)

def digest(code):
    return hmac.new(current_app.secret_key.encode(), ('recovery:'+code.upper().replace('-','').strip()).encode(),hashlib.sha256).hexdigest()

def complete_login(account, secret):
    session.clear(); session['user_id']=account['id']; session['auth_version']=_auth_version(account['password'],secret); session['csrf']=secrets.token_urlsafe(32)

def verify_code(uid, record, code, allow_recovery=True):
    code=code.strip(); now=int(time.time()); c=conn()
    if record['locked_until'] > now: return False
    if record['secret'] and len(code)==6 and code.isascii() and code.isdigit():
        secret=cipher().decrypt(record['secret'].encode()).decode(); totp=pyotp.TOTP(secret)
        for step in (now//30-1,now//30,now//30+1):
            if step>record['last_step'] and hmac.compare_digest(totp.at(step*30),code):
                result=c.execute('UPDATE account_security SET last_step=? WHERE user_id=? AND last_step<?',(step,uid,step)); c.commit()
                if result.rowcount == 1: clear_failures(uid); return True
    if allow_recovery and record['recovery_codes']:
        codes=json.loads(record['recovery_codes']); value=digest(code)
        if value in codes:
            codes.remove(value)
            result=c.execute('UPDATE account_security SET recovery_codes=? WHERE user_id=? AND recovery_codes=?',(json.dumps(codes),uid,record['recovery_codes'])); c.commit()
            if result.rowcount == 1: clear_failures(uid); return True
    record_failure(uid); return False

def register_security_routes(app, db, login_required, auth_version):
    global _db, _auth_version
    _db, _auth_version = db, auth_version
    @app.after_request
    def no_store_security(response):
        if request.path.startswith('/account/security') or request.path.startswith('/login/verify'):
            response.headers['Cache-Control']='no-store'; response.headers['Referrer-Policy']='no-referrer'
        return response

    @app.route('/login/verify',methods=['GET','POST'])
    def two_factor_challenge():
        uid=session.get('pending_user'); expires=session.get('pending_until',0)
        if not uid or expires<int(time.time()): session.clear(); return redirect(url_for('login'))
        account=db().execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not account: session.clear(); return redirect(url_for('login'))
        record=security_record(uid)
        if not record['secret'] or not hmac.compare_digest(session.get('pending_version',''),auth_version(account['password'],record['secret'])):
            session.clear(); return redirect(url_for('login'))
        if request.method=='POST':
            if verify_code(uid,record,request.form.get('code','')):
                complete_login(account,record['secret']); return redirect(url_for('dashboard'))
            flash('Invalid code or too many attempts. Try again later if locked.', 'error')
        return render_template('two_factor.html')

    @app.get('/account/avatar')
    @login_required
    def account_avatar():
        row=db().execute('SELECT avatar FROM user_profiles WHERE user_id=?',(g.user['id'],)).fetchone()
        if not row or not row['avatar']: abort(404)
        response=send_file(io.BytesIO(row['avatar']),mimetype='image/jpeg')
        response.headers['Cache-Control']='private, no-store'
        return response

    @app.route('/account/security',methods=['GET','POST'])
    @login_required
    def security_profile():
        uid=g.user['id']; record=security_record(uid)
        account=db().execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        db().execute('INSERT OR IGNORE INTO user_profiles(user_id) VALUES(?)',(uid,)); db().commit()
        profile=db().execute('SELECT * FROM user_profiles WHERE user_id=?',(uid,)).fetchone()
        if request.method=='POST':
            action=request.form.get('action',''); password=request.form.get('password','')
            if record['locked_until']>int(time.time()): flash('Too many attempts. Please wait before trying again.','error'); return redirect(url_for('security_profile'))
            if action in ('setup','disable','password'):
                if not check_password_hash(account['password'],password): record_failure(uid); flash('Password is incorrect.','error'); return redirect(url_for('security_profile'))
                if action in ('disable','password') and record['secret'] and not verify_code(uid,record,request.form.get('code','')):
                    flash('Invalid authenticator or recovery code.','error'); return redirect(url_for('security_profile'))
                clear_failures(uid)
            if action=='profile':
                name=request.form.get('name','').strip(); email=request.form.get('email','').strip(); phone=request.form.get('phone','').strip(); timezone=request.form.get('timezone','').strip(); bio=request.form.get('bio','').strip()
                if not name or len(name)>100 or len(email)>254 or (email and ('@' not in email or any(c.isspace() for c in email))) or len(phone)>40 or len(timezone)>100 or len(bio)>500:
                    flash('Please check the profile details and length limits.','error'); return redirect(url_for('security_profile'))
                try: ZoneInfo(timezone)
                except (ZoneInfoNotFoundError,ValueError): flash('Enter a valid time zone, such as Asia/Kolkata.','error'); return redirect(url_for('security_profile'))
                avatar=profile['avatar']; upload=request.files.get('avatar')
                if upload and upload.filename:
                    try:
                        raw=upload.read(2*1024*1024+1)
                        if len(raw)>2*1024*1024: raise ValueError('too large')
                        with Image.open(io.BytesIO(raw)) as im:
                            if im.format not in ('JPEG','PNG','WEBP') or im.width*im.height>16000000: raise ValueError('invalid image')
                            im.thumbnail((256,256)); im=im.convert('RGB'); out=io.BytesIO(); im.save(out,format='JPEG',quality=85); avatar=out.getvalue()
                    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
                        flash('Choose a valid JPG, PNG or WebP image under 2 MB.','error'); return redirect(url_for('security_profile'))
                if request.form.get('remove_avatar')=='1': avatar=None
                db().execute('UPDATE users SET name=? WHERE id=?',(name,uid))
                db().execute('UPDATE user_profiles SET email=?,phone=?,timezone=?,bio=?,avatar=? WHERE user_id=?',(email,phone,timezone,bio,avatar,uid)); db().commit()
                flash('Profile updated.','success'); return redirect(url_for('security_profile'))
            if action=='setup' and not record['secret']:
                secret=pyotp.random_base32(); encrypted=cipher().encrypt(secret.encode()).decode()
                db().execute('UPDATE account_security SET pending_secret=?,pending_until=? WHERE user_id=?',(encrypted,int(time.time())+600,uid)); db().commit()
                uri=pyotp.TOTP(secret).provisioning_uri(name=account['username'],issuer_name='Future Access LMS')
                image=qrcode.make(uri); output=io.BytesIO(); image.save(output,format='PNG')
                return render_template('security_profile.html',record=record,profile=profile,setup_secret=secret,qr=base64.b64encode(output.getvalue()).decode())
            if action=='enable' and not record['secret'] and record['pending_secret'] and record['pending_until']>int(time.time()):
                secret=cipher().decrypt(record['pending_secret'].encode()).decode(); code=request.form.get('code','').strip(); now=int(time.time()); step=next((x for x in (now//30-1,now//30,now//30+1) if len(code)==6 and code.isascii() and code.isdigit() and hmac.compare_digest(pyotp.TOTP(secret).at(x*30),code)),None)
                if step is None: record_failure(uid); flash('Invalid authenticator code. Start setup again.','error'); return redirect(url_for('security_profile'))
                recovery=[secrets.token_hex(5).upper() for _ in range(8)]
                result=db().execute('UPDATE account_security SET secret=?,pending_secret=NULL,pending_until=0,last_step=?,recovery_codes=?,failures=0,locked_until=0 WHERE user_id=? AND secret IS NULL AND pending_secret=?',(record['pending_secret'],step,json.dumps([digest(x) for x in recovery]),uid,record['pending_secret'])); db().commit()
                if result.rowcount != 1:
                    flash('Setup changed. Please try again.','error'); return redirect(url_for('security_profile'))
                session['auth_version']=auth_version(account['password'],record['pending_secret'])
                flash('Two-factor authentication is enabled. Save your recovery codes now.','success')
                return render_template('security_profile.html',record=security_record(uid),profile=profile,recovery=recovery)
            if action=='disable' and record['secret']:
                db().execute('UPDATE account_security SET secret=NULL,pending_secret=NULL,recovery_codes=NULL,last_step=-1 WHERE user_id=?',(uid,));db().commit();session['auth_version']=auth_version(account['password'],'');flash('Two-factor authentication disabled.','success')
            elif action=='password':
                new=request.form.get('new_password','')
                if len(new)<8 or len(new)>256 or new!=request.form.get('confirm_password',''): flash('Use matching passwords of 8 to 256 characters.','error')
                else:
                    hashed=generate_password_hash(new);db().execute('UPDATE users SET password=? WHERE id=?',(hashed,uid));db().commit();session['auth_version']=auth_version(hashed,record['secret'] or '');flash('Password changed. Other sessions have been signed out.','success')
            return redirect(url_for('security_profile'))
        return render_template('security_profile.html',record=record,profile=profile)
