import os,tempfile,unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash
import app as a
class GithubTests(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp();os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   for uid,username,role in [(1,'admin','teacher'),(2,'student','student')]:a.db().execute('INSERT INTO users(id,name,username,password,role) VALUES(?,?,?,?,?)',(uid,username,username,generate_password_hash('password123'),role))
   a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().commit()
  self.c=a.app.test_client();self.c.get('/login');self.post('/login',username='admin',password='password123')
 def tearDown(self):a.DB=self.old;os.unlink(self.path)
 def post(self,url,**data):
  with self.c.session_transaction() as s:csrf=s['csrf']
  return self.c.post(url,data={'csrf':csrf,**data},follow_redirects=True)
 def test_connection_and_permission(self):
  r=self.c.get('/admin/github');self.assertEqual(r.status_code,200);self.assertIn(b'Nillduke/future-access-lms',r.data)
  r=self.post('/admin/github',action='save',repository='Nillduke/future-access-lms',branch='main',token='github-test-secret',confirm_password='password123');self.assertIn(b'GitHub settings saved',r.data);self.assertNotIn(b'github-test-secret',r.data)
  with a.app.app_context():self.assertNotIn('github-test-secret',a.db().execute('SELECT token FROM github_settings').fetchone()['token'])
  with patch('github_features.github_read',side_effect=[{'full_name':'Nillduke/future-access-lms','private':False,'default_branch':'main'},{'commit':{'sha':'1'*40}}]):
   r=self.post('/admin/github',action='check');self.assertIn(b'Connected:',r.data);self.assertIn(b'111111111111',r.data)
  s=a.app.test_client();s.get('/login')
  with s.session_transaction() as session:csrf=session['csrf']
  s.post('/login',data={'csrf':csrf,'username':'student','password':'password123'});self.assertEqual(s.get('/admin/github').status_code,403)
 def test_reject_invalid_repository(self):
  r=self.post('/admin/github',action='save',repository='evil.com/foo/bar',branch='main',confirm_password='password123');self.assertIn(b'valid GitHub owner',r.data)
if __name__=='__main__':unittest.main()
