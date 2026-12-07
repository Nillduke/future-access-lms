import os,tempfile,unittest
from unittest.mock import patch, MagicMock
from werkzeug.security import generate_password_hash
import app as a
import mail_features as m
class EmailTests(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp(suffix='.sqlite3');os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   a.db().execute("INSERT INTO users(id,name,username,password,role) VALUES(1,'Admin','admin',?,'teacher')",(generate_password_hash('password123'),));a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().execute("INSERT INTO users(id,name,username,password,role) VALUES(2,'Student','student',?,'student')",(generate_password_hash('password123'),));a.db().commit()
  self.c=a.app.test_client();self.c.get('/login');self.post('/login',username='admin',password='password123')
 def tearDown(self): a.DB=self.old;os.unlink(self.path)
 def post(self,url,**data):
  with self.c.session_transaction() as session: csrf=session['csrf']
  return self.c.post(url,data={'csrf':csrf,**data},follow_redirects=True)
 def test_settings_send_and_permissions(self):
  r=self.post('/admin/email',action='save',host='smtp.example.com',port='587',security='starttls',smtp_username='mail@example.com',smtp_password='secret-LongUnique-9401',sender_name='Future Access',sender_email='mail@example.com',confirm_password='wrong')
  self.assertIn(b'Authentication failed',r.data)
  r=self.post('/admin/email',action='save',host='smtp.example.com',port='587',security='starttls',smtp_username='mail@example.com',smtp_password='secret-LongUnique-9401',sender_name='Future Access',sender_email='mail@example.com',confirm_password='password123')
  self.assertIn(b'SMTP settings saved',r.data);self.assertNotIn(b'secret-LongUnique-9401',r.data)
  with a.app.app_context():
   settings=a.db().execute('SELECT * FROM smtp_settings').fetchone();self.assertNotIn('secret-LongUnique-9401',settings['password']);self.assertEqual(m.cipher().decrypt(settings['password'].encode()),b'secret-LongUnique-9401')
  client=MagicMock();client.__enter__.return_value=client
  with patch.object(m,'public_address',return_value='1.1.1.1'),patch.object(m,'CheckedSMTP',return_value=client):
   r=self.post('/admin/email',action='send',recipient='reader@example.com',subject='Hello',body='Test message',confirm_password='password123')
   self.assertIn(b'accepted by the SMTP server',r.data);client.login.assert_called_once_with('mail@example.com','secret-LongUnique-9401');sent=client.send_message.call_args.args[0];self.assertEqual(str(sent['To']),'reader@example.com');self.assertEqual(str(sent['Subject']),'Hello')
  r=self.post('/admin/email',action='save',host='other.example.com',port='587',security='starttls',smtp_username='mail@example.com',smtp_password='',sender_name='Future Access',sender_email='mail@example.com',confirm_password='password123');self.assertIn(b'Enter the SMTP password',r.data)
  student=a.app.test_client();student.get('/login')
  with student.session_transaction() as session: csrf=session['csrf']
  student.post('/login',data={'csrf':csrf,'username':'student','password':'password123'});self.assertEqual(student.get('/admin/email').status_code,403)
 def test_reject_private_smtp(self):
  with patch.object(m.socket,'getaddrinfo',return_value=[(0,0,0,'',('127.0.0.1',587))]):
   with self.assertRaises(OSError):m.public_address('smtp.example.com',587)
  self.assertFalse(m.valid_host('127.0.0.1'));self.assertFalse(m.valid_address('test@example.com\nBcc:bad@example.com'))
if __name__=='__main__':unittest.main()
