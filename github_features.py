"""Read-only GitHub repository settings for administrators."""
import base64,hashlib,json,re,subprocess,time,urllib.error,urllib.parse,urllib.request
from pathlib import Path
from cryptography.fernet import Fernet,InvalidToken
from flask import current_app,flash,g,redirect,render_template,request,url_for
from werkzeug.security import check_password_hash
from security_features import security_record,record_failure,clear_failures,verify_code

BASE=Path(__file__).resolve().parent

def init_github_tables(db,mysql):
    pk='INT' if mysql else 'INTEGER'
    db.execute(f'CREATE TABLE IF NOT EXISTS github_settings (id {pk} PRIMARY KEY, repository VARCHAR(250) NOT NULL, branch VARCHAR(200) NOT NULL, token TEXT)')
    db.execute("INSERT OR IGNORE INTO github_settings(id,repository,branch) VALUES(1,'Nillduke/future-access-lms','main')")
    db.commit()

def cipher():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(('github-token:'+current_app.secret_key).encode()).digest()))

def valid_repository(value):
    return bool(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}',value)) and not value.endswith('.git') and '..' not in value

def valid_branch(value):
    return bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,199}',value)) and '..' not in value and '//' not in value and not value.endswith(('/', '.', '.lock'))

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def github_read(path, token):
    headers={'Accept':'application/vnd.github+json','User-Agent':'Future-Access-LMS','X-GitHub-Api-Version':'2022-11-28'}
    if token: headers['Authorization']='Bearer '+token
    req=urllib.request.Request('https://api.github.com'+path,headers=headers,method='GET')
    with urllib.request.build_opener(NoRedirect).open(req,timeout=10) as response:
        return json.loads(response.read(1024*1024).decode('utf-8'))

def local_checkout():
    def git(*args):
        return subprocess.run(['git',*args],cwd=BASE,capture_output=True,text=True,timeout=5,check=True).stdout.strip()
    try:
        branch=git('branch','--show-current'); commit=git('rev-parse','HEAD'); origin=git('remote','get-url','origin')
        match=re.fullmatch(r'https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?',origin)
        if not match: match=re.fullmatch(r'git@github\.com:([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?',origin)
        return {'repository':match.group(1) if match else 'Unavailable', 'branch':branch or 'Detached', 'commit':commit}
    except (OSError, subprocess.SubprocessError): return None

def register_github_routes(app,db,admin_required):
    @app.route('/admin/github',methods=['GET','POST'])
    @admin_required
    def github_settings():
        config=db().execute('SELECT * FROM github_settings WHERE id=1').fetchone(); status=None
        if request.method=='POST':
            action=request.form.get('action','')
            if action=='save':
                record=security_record(g.user['id']);account=db().execute('SELECT password FROM users WHERE id=?',(g.user['id'],)).fetchone()
                if record['locked_until']>int(time.time()): flash('Account is temporarily locked.','error');return redirect(url_for('github_settings'))
                if not check_password_hash(account['password'],request.form.get('confirm_password','')):
                    record_failure(g.user['id']);flash('Administrator authentication failed.','error');return redirect(url_for('github_settings'))
                if record['secret'] and not verify_code(g.user['id'],record,request.form.get('confirm_code','')):
                    flash('Administrator authentication failed.','error');return redirect(url_for('github_settings'))
                clear_failures(g.user['id'])
                repo=request.form.get('repository','').strip();branch=request.form.get('branch','').strip();token=request.form.get('token','').strip();remove=request.form.get('remove_token')=='1'
                if not valid_repository(repo) or not valid_branch(branch) or len(token)>1000 or (token and any(c.isspace() for c in token)):
                    flash('Enter a valid GitHub owner and repository, branch, and token.','error');return redirect(url_for('github_settings'))
                encrypted=None if remove else (cipher().encrypt(token.encode()).decode() if token else config['token'])
                db().execute('UPDATE github_settings SET repository=?,branch=?,token=? WHERE id=1',(repo,branch,encrypted));db().commit();flash('GitHub settings saved.','success');return redirect(url_for('github_settings'))
            elif action=='check':
                try:
                    token=cipher().decrypt(config['token'].encode()).decode() if config['token'] else ''
                    repo=urllib.parse.quote(config['repository'],safe='/');branch=urllib.parse.quote(config['branch'],safe='')
                    remote=github_read('/repos/'+repo,token); ref=github_read('/repos/'+repo+'/branches/'+branch,token)
                    status={'name':remote.get('full_name',''), 'visibility':'Private' if remote.get('private') else 'Public','default_branch':remote.get('default_branch',''),'remote_commit':ref['commit']['sha'], 'checked_branch':config['branch']}
                except (OSError, ValueError, KeyError, urllib.error.URLError, InvalidToken): flash('Could not read the repository or branch. Check its name, token permissions and network access.','error')
            else: flash('Invalid action.','error')
        response=app.make_response(render_template('github_settings.html',config=config,status=status,checkout=local_checkout(),has_2fa=bool(security_record(g.user['id'])['secret'])))
        response.headers['Cache-Control']='no-store'
        return response
