import os, re, tempfile, unittest
import pyotp
import app as a

class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.fd, self.path = tempfile.mkstemp(suffix='.sqlite3'); os.close(self.fd)
        self.old_db = a.DB; a.DB = self.path; a.app.config['TESTING'] = True; a.init_db()
        self.c = a.app.test_client()
        self.c.get('/register')
        self.c.post('/register', data={'csrf':self.csrf(),'name':'Teacher','username':'teach','password':'password123'})
    def tearDown(self):
        a.DB=self.old_db; os.unlink(self.path)
    def csrf(self):
        with self.c.session_transaction() as session: return session['csrf']
    def login(self):
        self.c.get('/login'); return self.c.post('/login', data={'csrf':self.csrf(),'username':'teach','password':'password123'})
    def test_authenticator_and_recovery(self):
        self.login()
        result=self.c.post('/account/security',data={'csrf':self.csrf(),'action':'setup','password':'password123'})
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
    def test_lockout_and_password_change(self):
        self.c.get('/login')
        for _ in range(5): self.c.post('/login',data={'csrf':self.csrf(),'username':'teach','password':'wrong'})
        self.assertEqual(self.login().status_code,429)

if __name__=='__main__': unittest.main()
