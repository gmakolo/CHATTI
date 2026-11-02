"""Signup validation and legacy-auth regression tests; isolated from the real database."""
import os
import tempfile
import unittest
from html.parser import HTMLParser
from unittest.mock import patch
from sqlalchemy.exc import IntegrityError

sandbox = tempfile.TemporaryDirectory(prefix='chatti-signup-', ignore_cleanup_errors=True)
os.environ['CHATTI_INSTANCE_PATH'] = sandbox.name
os.environ['CHATTI_DATABASE_URI'] = 'sqlite:///signup-test.db'
import app as chatti
from app import app, db, User
from werkzeug.security import generate_password_hash, check_password_hash

class Inputs(HTMLParser):
    def __init__(self, html):
        super().__init__(); self.values={}; self.feed(html)
    def handle_starttag(self, tag, attrs):
        values=dict(attrs)
        if tag=='input' and 'name' in values:
            self.values[values['name']]=values.get('value','')

class SignupTests(unittest.TestCase):
    def setUp(self):
        app.config['TESTING']=True
        chatti.expiry_cleanup_started=True
        chatti.online_sessions.clear(); chatti.chat_room_viewers.clear()
        self.ctx=app.app_context(); self.ctx.push()
        db.drop_all(); chatti.ensure_schema()
        self.legacy_hash=generate_password_hash('old123')
        db.session.add(User(username='Existing', email='existing@example.test', password=self.legacy_hash))
        db.session.commit()
        self.client=app.test_client()

    def tearDown(self):
        db.session.remove(); db.engine.dispose(); self.ctx.pop()

    def submit(self, **changes):
        fields=dict(username='NewPerson',email='new@example.test',password='A valid passphrase!')
        fields.update(changes)
        return self.client.post('/signup',data=fields)

    def assert_preserved(self,response,username,email):
        self.assertEqual(response.status_code,422)
        values=Inputs(response.get_data(as_text=True)).values
        self.assertEqual(values['username'],username)
        self.assertEqual(values['email'],email)
        self.assertEqual(values['password'],'', 'Passwords must not be echoed into HTML')
        self.assertEqual(User.query.count(),1)

    def test_short_and_long_password_preserve_valid_identity(self):
        for password in ('short','x'*129):
            with self.subTest(length=len(password)):
                response=self.submit(password=password)
                self.assert_preserved(response,'NewPerson','new@example.test')
                self.assertIn('id="password-error"',response.get_data(as_text=True))
                self.assertIn('aria-invalid="true"',response.get_data(as_text=True))

    def test_invalid_email_and_used_identities_preserve_fields(self):
        for fields in ({'email':'not-an-email'}, {'username':'eXiStInG'}, {'email':'EXISTING@example.test'}):
            with self.subTest(fields=fields):
                response=self.submit(**fields)
                self.assert_preserved(response,fields.get('username','NewPerson'),fields.get('email','new@example.test'))

    def test_all_fields_are_validated_independently(self):
        result=self.client.post('/signup',data={'username':'!','email':'bad','password':'tiny'},headers={'Accept':'application/json'})
        self.assertEqual(result.status_code,422)
        self.assertEqual(set(result.json['errors']),{'username','email','password'})
        self.assertNotIn('tiny',result.get_data(as_text=True))

    def test_flexible_passwords_and_login_without_truncation(self):
        for i,password in enumerate(('12345678','Ninechars','A much longer passphrase with spaces & symbols!','x'*128,'🙂'*8)):
            with self.subTest(length=len(password)):
                email=f'new{i}@example.test'
                response=self.submit(username=f'NewPerson{i}',email=email,password=password)
                self.assertEqual(response.status_code,302)
                user=User.query.filter_by(email=email).one()
                self.assertNotEqual(user.password,password)
                self.assertTrue(check_password_hash(user.password,password))
                self.assertFalse(check_password_hash(user.password,password[:-1]))
                login=self.client.post('/login',data={'email':email,'password':password})
                self.assertEqual(login.location,'/friends')
                self.client.get('/logout')

    def test_existing_short_password_and_records_remain_unchanged(self):
        response=self.client.post('/login',data={'email':'existing@example.test','password':'old123'})
        self.assertEqual(response.location,'/friends')
        self.assertEqual(User.query.filter_by(username='Existing').one().password,self.legacy_hash)
        self.assertEqual(User.query.count(),1)

    def test_json_errors_can_be_corrected_without_restarting_signup(self):
        fields={'username':'NewPerson','email':'new@example.test','password':'tiny'}
        response=self.client.post('/signup',data=fields,headers={'Accept':'application/json'})
        self.assertEqual(set(response.json['errors']),{'password'})
        fields['password']='A corrected long password!'
        response=self.client.post('/signup',data=fields,headers={'Accept':'application/json'})
        self.assertEqual(response.status_code,201)
        self.assertEqual(response.json['redirect'],'/login')
        self.assertEqual(User.query.count(),2)

    def test_concurrent_signup_conflict_is_field_specific(self):
        with patch.object(chatti,'username_taken',side_effect=[False,True]), patch.object(chatti,'username_suggestions',return_value=['NewPerson123']), patch.object(db.session,'commit',side_effect=IntegrityError('insert',{},Exception('unique'))):
            response=self.submit()
        self.assert_preserved(response,'NewPerson','new@example.test')
        self.assertIn('just taken',response.get_data(as_text=True))

    def test_reset_password_uses_same_policy(self):
        user=User.query.one()
        token=chatti.reset_serializer().dumps({'user_id':user.id,'email':user.email,'password_hash':user.password})
        password='Long reset passphrase!'
        result=self.client.post(f'/reset-password/{token}',data={'password':password,'confirm_password':password})
        self.assertEqual(result.location,'/login')
        self.assertTrue(check_password_hash(db.session.get(User,user.id).password,password))

if __name__=='__main__': unittest.main(verbosity=2)
