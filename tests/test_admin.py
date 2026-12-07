import os,tempfile,unittest
import app as a
from werkzeug.security import generate_password_hash
class AdminPermissions(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp(suffix='.sqlite3');os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db();
  with a.app.app_context():
   a.db().execute("INSERT INTO users(id,name,username,password,role) VALUES(1,'Admin','admin',?,'teacher')",(generate_password_hash('password123'),));a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().commit()
  self.admin=a.app.test_client();self.login(self.admin,'admin');self.post(self.admin,'/admin',action='create_user',name='Teacher',username='teacher',password='password123',role='teacher');self.post(self.admin,'/admin',action='create_user',name='Student',username='student',password='password123',role='student');self.teacher=a.app.test_client();self.student=a.app.test_client();self.login(self.teacher,'teacher');self.login(self.student,'student')
 def tearDown(self): a.DB=self.old;os.unlink(self.path)
 def csrf(self,c):
  with c.session_transaction() as s: return s['csrf']
 def post(self,c,url,**data): return c.post(url,data={'csrf':self.csrf(c),**data})
 def login(self,c,user): c.get('/login');self.post(c,'/login',username=user,password='password123')
 def test_admin_only_assignment_and_access(self):
  self.assertEqual(self.admin.get('/admin').status_code,200)
  for c in (self.teacher,self.student):
   self.assertEqual(c.get('/admin').status_code,403);self.assertEqual(c.get('/manage/course').status_code,403)
   self.assertEqual(self.post(c,'/admin/course-membership',action='add',course_id=1,user_id=3).status_code,403)
   self.assertEqual(self.post(c,'/schedule',title='Unauthorized').status_code,403)
  self.assertEqual(self.student.get('/').status_code,403)
  self.post(self.admin,'/admin/course-membership',action='add',course_id=1,user_id=2)
  self.post(self.admin,'/admin/course-membership',action='add',course_id=1,user_id=3)
  self.assertEqual(self.student.get('/').status_code,200)
  self.assertIn(b'HTML5 Fundamentals',self.student.get('/?chapter=8').data)
  self.assertIn(b'HTML builds page structure',self.student.get('/chapter/8').data)
  self.assertIn(b'Course card builder',self.student.get('/chapter-tool/8').data)
  self.assertEqual(self.student.get('/thank-you?chapter=8').status_code,200)
  self.assertEqual(self.post(self.student,'/progress/8').status_code,302)
  self.post(self.teacher,'/assignments/new',title='Task',description='Example',chapter=1)
  self.assertEqual(self.student.get('/assignments/1').status_code,404)
  self.post(self.admin,'/admin/teacher-student',action='add',teacher_id=2,student_id=3)
  self.assertEqual(self.student.get('/assignments/1').status_code,200)
  self.post(self.admin,'/admin/teacher-student',action='remove',teacher_id=2,student_id=3)
  self.assertEqual(self.student.get('/assignments/1').status_code,404)
  self.post(self.admin,'/admin/course-membership',action='remove',course_id=1,user_id=3)
  self.assertEqual(self.student.get('/').status_code,403)
  self.assertEqual(self.admin.get('/register').status_code,404)
  self.assertEqual(a.app.test_client().get('/register').status_code,404)
if __name__=='__main__':unittest.main()
