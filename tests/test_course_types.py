import os, tempfile, unittest
from werkzeug.security import generate_password_hash
import app as a

class CourseTypesTest(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp();os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   for uid,role in ((1,'teacher'),(2,'student')): a.db().execute('INSERT INTO users(id,name,username,password,role) VALUES(?,?,?,?,?)',(uid,role,role,generate_password_hash('password123'),role))
   a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().commit()
  self.c=a.app.test_client();self.c.get('/login');self.post('/login',username='teacher',password='password123')
 def tearDown(self): a.DB=self.old;os.unlink(self.path)
 def post(self,url,**data):
  with self.c.session_transaction() as sess: csrf=sess['csrf']
  return self.c.post(url,data={'csrf':csrf,**data},follow_redirects=True)
 def test_catalog_and_batch(self):
  r=self.c.get('/admin/course-types');self.assertIn(b'Weekday',r.data);self.assertIn(b'Weekend',r.data)
  self.post('/admin/course-types',action='create',name='Evening')
  r=self.post('/admin/course-types',action='create',name='evening');self.assertIn(b'already exists',r.data)
  r=self.post('/manage/batches',course_id=1,name='Batch A',type_id=2,start_date='2099-01-01',description='');self.assertIn(b'Upcoming',r.data);self.assertIn(b'Weekend',r.data)
  self.post('/admin/course-types',action='archive',type_id=2)
  r=self.post('/manage/batches/1',name='Batch A',type_id=2,start_date='2000-01-01',description='');self.assertIn(b'Ongoing',r.data);self.assertIn(b'archived',r.data)
  self.post('/manage/batches',course_id=1,name='Bad',type_id=2,start_date='2099-01-01',description='')
  self.post('/manage/batches',course_id=1,name='Bad date',type_id=1,start_date='2099-02-30',description='')
  with a.app.app_context(): self.assertEqual(a.db().execute('SELECT COUNT(*) FROM batches').fetchone()[0],1)
  a.init_db()
  with a.app.app_context(): self.assertEqual(a.db().execute('SELECT active FROM course_type_options WHERE id=2').fetchone()[0],0)
 def test_access(self):
  c=a.app.test_client();c.get('/login')
  with c.session_transaction() as sess: csrf=sess['csrf']
  c.post('/login',data={'csrf':csrf,'username':'student','password':'password123'})
  self.assertEqual(c.get('/admin/course-types').status_code,403);self.assertEqual(c.get('/manage/course').status_code,403)
if __name__=='__main__': unittest.main()
