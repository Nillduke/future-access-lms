import io, os, tempfile, unittest
from werkzeug.security import generate_password_hash
import app as a

class MultiCourseTests(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp();os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   db=a.db()
   for uid,name,role in [(1,'admin','teacher'),(2,'teacher','teacher'),(3,'student','student'),(4,'other','student')]:db.execute('INSERT INTO users(id,name,username,password,role) VALUES(?,?,?,?,?)',(uid,name,name,generate_password_hash('password123'),role))
   db.execute('INSERT INTO admin_users(user_id) VALUES(1)');db.execute("INSERT INTO courses(id,title,description) VALUES(2,'Web Course','Learn web')")
   for uid in (2,3):db.execute('INSERT INTO course_memberships(course_id,user_id) VALUES(2,?)',(uid,))
   db.execute('INSERT INTO course_memberships(course_id,user_id) VALUES(1,4)');db.execute('INSERT INTO teacher_students(teacher_id,student_id) VALUES(2,3)');db.execute('INSERT INTO teacher_students(teacher_id,student_id) VALUES(2,4)');db.commit()
  self.admin=self.client('admin');self.teacher=self.client('teacher');self.student=self.client('student');self.other=self.client('other')
 def tearDown(self):
  with a.app.app_context():
   for f in a.db().execute('SELECT stored_name FROM homework_files').fetchall():(a.BASE/'homework_uploads'/f['stored_name']).unlink(missing_ok=True)
  a.DB=self.old;os.unlink(self.path)
 def client(self,name):
  c=a.app.test_client();c.get('/login');self.post(c,'/login',username=name,password='password123');return c
 def post(self,c,url,**data):
  with c.session_transaction() as sess: csrf=sess['csrf']
  return c.post(url,data={'csrf':csrf,**data})
 def test_course_separation_and_homework_review(self):
  self.assertEqual(self.student.get('/courses/2').status_code,200);self.assertEqual(self.other.get('/courses/2').status_code,403)
  self.assertEqual(self.teacher.get('/admin/courses/2/lessons').status_code,403)
  self.post(self.admin,'/admin/courses/2/lessons',number=1,title='HTML Basics',content='<p>Build a web page</p><script>bad</script>')
  self.assertIn(b'HTML Basics',self.student.get('/courses/2').data);self.post(self.student,'/courses/2/lessons/1/complete');self.assertIn(b'Completed',self.student.get('/courses/2').data);self.assertEqual(self.post(self.other,'/courses/2/lessons/1/complete').status_code,403);self.assertNotIn(b'<script>bad</script>',self.student.get('/courses/2').data)
  self.post(self.teacher,'/assignments/new',course_id=2,chapter=1,title='Build a page',description='Create HTML')
  self.assertEqual(self.student.get('/assignments/1').status_code,200);self.assertEqual(self.other.get('/assignments/1').status_code,403)
  self.assertIn(b'Build a page',self.student.get('/dashboard').data);self.assertNotIn(b'Build a page',self.other.get('/dashboard').data)
  self.post(self.student,'/assignments/1',answer='My work',homework=(io.BytesIO(b'hello'), 'work.txt'))
  with a.app.app_context():
   sub=a.db().execute('SELECT id FROM submissions').fetchone()['id'];file_id=a.db().execute('SELECT id FROM homework_files').fetchone()['id']
  self.assertEqual(self.other.get('/homework/'+str(file_id)).status_code,404)
  response=self.teacher.get('/homework/'+str(file_id));self.assertEqual(response.data,b'hello');response.close()
  self.post(self.teacher,'/submissions/'+str(sub)+'/review',score='90',feedback='Well done')
  self.assertIn(b'90/100',self.student.get('/assignments/1').data)
  self.post(self.admin,'/admin/course-membership',action='remove',course_id=2,user_id=2)
  self.assertEqual(self.teacher.get('/homework/'+str(file_id)).status_code,404)
  self.assertEqual(self.post(self.teacher,'/submissions/'+str(sub)+'/review',score='80').status_code,404)
 def test_teacher_cannot_assign_to_unassigned_course(self):
  self.post(self.teacher,'/assignments/new',course_id=1,chapter=1,title='Blocked',description='No access')
  with a.app.app_context():self.assertEqual(a.db().execute('SELECT count(*) FROM assignments').fetchone()[0],0)
if __name__=='__main__':unittest.main()
