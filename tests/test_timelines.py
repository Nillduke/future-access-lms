import io,os,tempfile,unittest
from PIL import Image
from werkzeug.security import generate_password_hash
import app as a
from content_features import ROOT
class TimelineTests(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp();os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   for uid,username,role in [(1,'admin','teacher'),(2,'student','student')]:a.db().execute('INSERT INTO users(id,name,username,password,role) VALUES(?,?,?,?,?)',(uid,username,username,generate_password_hash('password123'),role))
   a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().commit()
  self.c=a.app.test_client();self.c.get('/login');self.post('/login',username='admin',password='password123')
 def tearDown(self):
  with a.app.app_context():
   for row in a.db().execute('SELECT filename FROM course_media').fetchall():(ROOT/row['filename']).unlink(missing_ok=True)
  a.DB=self.old;os.unlink(self.path)
 def post(self,url,**data):
  with self.c.session_transaction() as session:csrf=session['csrf']
  return self.c.post(url,data={'csrf':csrf,**data},follow_redirects=True)
 def test_timeline_workflow(self):
  r=self.c.get('/admin/timelines');self.assertIn(b'1 month',r.data);self.assertIn(b'6 months',r.data)
  r=self.post('/admin/timelines',action='create',quantity='8',unit='week');self.assertIn(b'Timeline saved',r.data)
  with a.app.app_context():tid=a.db().execute("SELECT id FROM timeline_options WHERE quantity=8 AND unit='week'").fetchone()['id']
  img=io.BytesIO();Image.new('RGB',(12,12),'blue').save(img,format='PNG');img.seek(0)
  r=self.post('/admin',action='create_course',course_type_id=1,title='Eight weeks',description='Example',timeline_id=tid,feature_image=(img,'cover.png'));self.assertIn(b'Course created',r.data);self.assertIn(b'8 weeks',r.data)
  self.post('/admin/timelines',action='archive',timeline_id=tid)
  with a.app.app_context():self.assertEqual(a.db().execute('SELECT timeline_id FROM course_timelines WHERE course_id=2').fetchone()['timeline_id'],tid)
  r=self.post('/admin',action='edit_course',course_id=2,title='Eight weeks',description='Example',timeline_id=tid);self.assertIn(b'Course updated',r.data)
  r=self.post('/admin/timelines',action='edit',timeline_id=tid,quantity='9',unit='week');self.assertIn(b'9 weeks',r.data)
  r=self.c.get('/dashboard');self.assertIn(b'9 weeks',r.data)
  a.init_db()
  with a.app.app_context():self.assertEqual(a.db().execute("SELECT COUNT(*) FROM timeline_options WHERE quantity=8 AND unit='week'").fetchone()[0],0)
 def test_admin_only_and_invalid(self):
  s=a.app.test_client();s.get('/login')
  with s.session_transaction() as session:csrf=session['csrf']
  s.post('/login',data={'csrf':csrf,'username':'student','password':'password123'});self.assertEqual(s.get('/admin/timelines').status_code,403)
  r=self.post('/admin/timelines',action='create',quantity='0',unit='month');self.assertIn(b'Enter a duration',r.data)
if __name__=='__main__':unittest.main()
