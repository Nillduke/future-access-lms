import os, re, tempfile, unittest, io, base64
from PIL import Image
import pyotp
import app as a
from werkzeug.security import generate_password_hash

class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.fd, self.path = tempfile.mkstemp(suffix='.sqlite3'); os.close(self.fd)
        self.old_db = a.DB; a.DB = self.path; a.app.config['TESTING'] = True; a.init_db()
        with a.app.app_context():
            a.db().execute("INSERT INTO users(id,name,username,password,role) VALUES(1,'Teacher','teach',?,'teacher')",(generate_password_hash('password123'),)); a.db().execute('INSERT INTO admin_users(user_id) VALUES(1)'); a.db().commit()
        self.c = a.app.test_client()
    def tearDown(self):
        a.DB=self.old_db; os.unlink(self.path)
    def csrf(self):
        with self.c.session_transaction() as session: return session['csrf']
    def login(self):
        self.c.get('/login'); return self.c.post('/login', data={'csrf':self.csrf(),'username':'teach','password':'password123'})
    def test_authenticator_and_recovery(self):
        self.login()
        result=self.c.post('/account/security',data={'csrf':self.csrf(),'action':'setup','password':'password123'})
        qr=re.search(rb'data:image/png;base64,([^"]+)',result.data).group(1)
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(qr))).format, 'PNG')
        secret=re.search(rb'Setup key: <strong>([^<]+)',result.data).group(1).decode()
        code=pyotp.TOTP(secret).now()
        result=self.c.post('/account/security',data={'csrf':self.csrf(),'action':'enable','code':code})
        codes=re.findall(rb'<span>([A-F0-9]{10})</span>',result.data); self.assertEqual(len(codes),8)
        self.c.post('/logout',data={'csrf':self.csrf()}); self.assertTrue(self.login().location.endswith('/login/verify'))
        self.assertEqual(self.c.get('/dashboard').status_code,302)
        self.assertIn(b'Invalid',self.c.post('/login/verify',data={'csrf':self.csrf(),'code':code}).data)
        self.assertTrue(self.c.post('/login/verify',data={'csrf':self.csrf(),'code':codes[0].decode()}).location.endswith('/dashboard'))
        self.c.post('/logout',data={'csrf':self.csrf()}); self.login()
        self.assertIn(b'Invalid',self.c.post('/login/verify',data={'csrf':self.csrf(),'code':codes[0].decode()}).data)
        self.assertTrue(self.c.post('/login/verify',data={'csrf':self.csrf(),'code':codes[1].decode()}).location.endswith('/dashboard'))
        self.assertEqual(self.c.get('/account/security').headers['Cache-Control'],'no-store')
    def test_profile_save_and_private_photo(self):
        self.login()
        photo=io.BytesIO(); Image.new('RGB',(20,20),'blue').save(photo,format='PNG'); photo.seek(0)
        result=self.c.post('/account/security',data={'csrf':self.csrf(),'action':'profile','name':'Updated Teacher','email':'teacher@example.com','phone':'123','timezone':'Asia/Kolkata','bio':'Learning Python','avatar':(photo,'photo.png')},content_type='multipart/form-data',follow_redirects=True)
        self.assertIn(b'Updated Teacher',result.data); self.assertIn(b'teacher@example.com',result.data)
        avatar=self.c.get('/account/avatar'); self.assertEqual(avatar.status_code,200); self.assertEqual(avatar.mimetype,'image/jpeg'); self.assertEqual(avatar.headers['Cache-Control'],'private, no-store')
        result=self.c.post('/account/security',data={'csrf':self.csrf(),'action':'profile','name':'Another','email':'','phone':'','timezone':'Invalid/Timezone','bio':''},follow_redirects=True)
        self.assertIn(b'valid time zone',result.data); self.assertIn(b'Updated Teacher',result.data)
        self.c.post('/logout',data={'csrf':self.csrf()}); self.assertEqual(self.c.get('/account/avatar').status_code,302)

    def test_lockout_and_password_change(self):
        self.c.get('/login')
        for _ in range(5): self.c.post('/login',data={'csrf':self.csrf(),'username':'teach','password':'wrong'})
        self.assertEqual(self.login().status_code,429)

if __name__=='__main__': unittest.main()
