"""Administrator-managed outbound SMTP, with encrypted credentials."""
import base64, hashlib, ipaddress, re, smtplib, socket, ssl
from email.message import EmailMessage
from email.utils import parseaddr
from email.headerregistry import Address
from cryptography.fernet import Fernet, InvalidToken
from flask import current_app, flash, g, redirect, render_template, request, url_for
from werkzeug.security import check_password_hash
from security_features import security_record, record_failure, clear_failures, verify_code

def init_mail_tables(db, mysql):
    pk='INT' if mysql else 'INTEGER'
    db.execute(f'''CREATE TABLE IF NOT EXISTS smtp_settings (id {pk} PRIMARY KEY, host VARCHAR(253) NOT NULL, port {pk} NOT NULL, security VARCHAR(10) NOT NULL, username VARCHAR(254) NOT NULL, password TEXT NOT NULL, sender_name VARCHAR(100) NOT NULL, sender_email VARCHAR(254) NOT NULL)''')
    db.commit()

def cipher():
    key=base64.urlsafe_b64encode(hashlib.sha256(('smtp-credentials:'+current_app.secret_key).encode()).digest())
    return Fernet(key)

def valid_address(address):
    if not address or len(address)>254 or any(ch in address for ch in '\r\n\t '): return False
    display,parsed=parseaddr(address)
    if display or parsed!=address or address.count('@')!=1: return False
    local,domain=address.rsplit('@',1)
    return bool(local and '.' in domain and not domain.startswith('.') and not domain.endswith('.'))

def valid_host(host):
    if not host or len(host)>253 or host.endswith('.'): return False
    try: ipaddress.ip_address(host); return False
    except ValueError: pass
    return all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?', label) for label in host.split('.')) and '.' in host

def public_address(host, port):
    addresses=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    if not addresses: raise OSError('DNS returned no addresses')
    ips={row[4][0] for row in addresses}
    if not all(ipaddress.ip_address(ip).is_global for ip in ips): raise OSError('SMTP address must be public')
    return next(iter(ips))

class CheckedSMTP(smtplib.SMTP):
    def __init__(self, host, port, ip, timeout):
        self.checked_ip=ip
        super().__init__(host,port,timeout=timeout)
    def _get_socket(self, host, port, timeout):
        return socket.create_connection((self.checked_ip,port),timeout)

class CheckedSMTPSSL(smtplib.SMTP_SSL):
    def __init__(self, host, port, ip, timeout):
        self.checked_ip=ip
        super().__init__(host,port,timeout=timeout,context=ssl.create_default_context())
    def _get_socket(self, host, port, timeout):
        sock=socket.create_connection((self.checked_ip,port),timeout)
        try: return self.context.wrap_socket(sock,server_hostname=self._host)
        except Exception: sock.close(); raise

def send_email(config,recipient,subject,body):
    ip=public_address(config['host'],config['port'])
    message=EmailMessage();message['From']=Address(display_name=config['sender_name'],addr_spec=config['sender_email']);message['To']=recipient;message['Subject']=subject;message.set_content(body)
    cls=CheckedSMTPSSL if config['security']=='ssl' else CheckedSMTP
    with cls(config['host'],config['port'],ip,15) as client:
        if config['security']=='starttls': client.ehlo();client.starttls(context=ssl.create_default_context());client.ehlo()
        client.login(config['username'],cipher().decrypt(config['password'].encode()).decode())
        client.send_message(message)

def register_mail_routes(app, db, admin_required):
    def reauthenticate():
        account=db().execute('SELECT password FROM users WHERE id=?',(g.user['id'],)).fetchone()
        record=security_record(g.user['id'])
        import time
        if record['locked_until']>int(time.time()): return False
        if not check_password_hash(account['password'],request.form.get('confirm_password','')):
            record_failure(g.user['id']); return False
        if record['secret'] and not verify_code(g.user['id'],record,request.form.get('confirm_code','')): return False
        clear_failures(g.user['id']); return True
    @app.route('/admin/email',methods=['GET','POST'])
    @admin_required
    def admin_email():
        settings=db().execute('SELECT * FROM smtp_settings WHERE id=1').fetchone()
        if request.method=='POST':
            action=request.form.get('action','')
            if not reauthenticate(): flash('Authentication failed or the account is temporarily locked.','error');return redirect(url_for('admin_email'))
            if action=='save':
                host=request.form.get('host','').strip().lower();port=request.form.get('port',type=int);security=request.form.get('security','');username=request.form.get('smtp_username','').strip();password=request.form.get('smtp_password','');sender_name=request.form.get('sender_name','').strip();sender_email=request.form.get('sender_email','').strip()
                if not valid_host(host) or not port or not 1<=port<=65535 or security not in ('starttls','ssl') or not username or len(username)>254 or len(password)>1024 or len(sender_name)>100 or any(ch in sender_name for ch in '\r\n') or not valid_address(sender_email): flash('Check the SMTP host, port, credentials and sender address.','error');return redirect(url_for('admin_email'))
                if not password and (not settings or settings['host']!=host or settings['username']!=username): flash('Enter the SMTP password when adding an account or changing its host or username.','error');return redirect(url_for('admin_email'))
                encrypted=cipher().encrypt(password.encode()).decode() if password else settings['password']
                if settings: db().execute('UPDATE smtp_settings SET host=?,port=?,security=?,username=?,password=?,sender_name=?,sender_email=? WHERE id=1',(host,port,security,username,encrypted,sender_name,sender_email))
                else: db().execute('INSERT INTO smtp_settings(id,host,port,security,username,password,sender_name,sender_email) VALUES(1,?,?,?,?,?,?,?)',(host,port,security,username,encrypted,sender_name,sender_email))
                db().commit();flash('SMTP settings saved.','success')
            elif action=='send':
                recipient=request.form.get('recipient','').strip();subject=request.form.get('subject','').strip();body=request.form.get('body','').strip()
                if not settings or not valid_address(recipient) or not subject or len(subject)>200 or any(ch in subject for ch in '\r\n') or not body or len(body)>20000: flash('Check the recipient, subject, message, and saved SMTP settings.','error')
                else:
                    try: send_email(settings,recipient,subject,body);flash('Email accepted by the SMTP server.','success')
                    except (OSError, smtplib.SMTPException, ssl.SSLError, InvalidToken, UnicodeError, ValueError): current_app.logger.warning('SMTP send failed for administrator request');flash('Email could not be sent. Check the SMTP settings, credentials, network access and provider rules.','error')
            else: flash('Invalid action.','error')
            return redirect(url_for('admin_email'))
        response=app.make_response(render_template('admin_email.html',settings=settings,has_2fa=bool(security_record(g.user['id'])['secret'])))
        response.headers['Cache-Control']='no-store';return response
