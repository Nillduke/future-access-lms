"""Create the first administrator from the server console only."""
import getpass
from werkzeug.security import generate_password_hash
from app import app, db

def main():
    with app.app_context():
        if db().execute('SELECT COUNT(*) FROM admin_users').fetchone()[0]:
            raise SystemExit('An administrator already exists; no account was created.')
        name=input('Full name: ').strip(); username=input('Username: ').strip()
        password=getpass.getpass('Password (at least 12 characters): ')
        if password!=getpass.getpass('Confirm password: '): raise SystemExit('Passwords do not match.')
        if not name or len(name)>100 or not username or len(username)>60 or not 12<=len(password)<=256: raise SystemExit('Invalid account details.')
        try:
            db().execute("INSERT INTO users(name,username,password,role) VALUES(?,?,?,'teacher')",(name,username,generate_password_hash(password)))
            uid=db().execute('SELECT id FROM users WHERE username=?',(username,)).fetchone()['id']
            db().execute('INSERT INTO admin_users(user_id) VALUES(?)',(uid,));db().commit()
        except Exception:
            db().rollback(); raise
        print('Administrator created. Sign in and enable two-factor authentication.')
if __name__=='__main__': main()
