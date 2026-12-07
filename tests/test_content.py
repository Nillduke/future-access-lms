import os,tempfile,io,unittest
from PIL import Image
from werkzeug.security import generate_password_hash
import app as a
from content_features import clean_html,ROOT
class ContentTests(unittest.TestCase):
 def setUp(self):
  fd,self.path=tempfile.mkstemp();os.close(fd);self.old=a.DB;a.DB=self.path;a.app.config['TESTING']=True;a.init_db()
  with a.app.app_context():
   a.db().execute("INSERT INTO users(id,name,username,password,role) VALUES(1,'Admin','admin',?,'teacher')",(generate_password_hash('password123'),));a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)');a.db().commit()
  self.c=a.app.test_client();self.c.get('/login');self.post('/login',username='admin',password='password123')
 def tearDown(self):
  with a.app.app_context():
   rows=a.db().execute('SELECT filename FROM course_media').fetchall()
   for item in rows:(ROOT/item['filename']).unlink(missing_ok=True)
  a.DB=self.old;os.unlink(self.path)
 def post(self,url,**data):
  with self.c.session_transaction() as session: csrf=session['csrf']
  return self.c.post(url,data={'csrf':csrf,**data},follow_redirects=True)
 def test_feature_required_and_sanitized(self):
  r=self.post('/admin',action='create_course',course_type_id=1,timeline_id=1,title='New Course',description='<p>Learn <strong>Python</strong></p>');self.assertIn(b'Please select an image',r.data)
  with a.app.app_context():self.assertEqual(a.db().execute('SELECT COUNT(*) FROM courses').fetchone()[0],1)
  image=io.BytesIO();Image.new('RGB',(32,32),'blue').save(image,format='PNG');image.seek(0)
  r=self.post('/admin',action='create_course',course_type_id=1,timeline_id=1,title='New Course',description='<p>Learn <strong>Python</strong></p><img src=x onerror=alert(1)>',feature_image=(image,'cover.png'))
  self.assertIn(b'Course created',r.data)
  with a.app.app_context():
   course=a.db().execute('SELECT * FROM courses WHERE id=2').fetchone();photo=a.db().execute('SELECT filename FROM course_media WHERE course_id=2').fetchone();self.assertIn('<strong>Python</strong>',course['description']);self.assertNotIn('onerror',course['description'])
  response=self.c.get('/media/content/'+photo['filename']);self.assertEqual(response.status_code,200);response.close()
  self.assertEqual(a.app.test_client().get('/media/content/'+photo['filename']).status_code,302)
 def test_html_sanitizer(self):
  html=clean_html('<p onclick="alert(1)">Hello <a href="javascript:alert(1)">link</a><script>alert(2)</script></p>')
  self.assertNotIn('onclick',html);self.assertNotIn('javascript:',html);self.assertNotIn('<script',html)
if __name__=='__main__':unittest.main()
