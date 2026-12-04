from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase
from django.utils import timezone
from .auth_throttle import LIMIT,WINDOW,bucket_for
from .models import AuthAttemptBucket,Member

class AuthThrottleTests(TransactionTestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(username='synthetic_throttle',password='Cobalt!River7-921')
        self.member=Member.objects.create(active=True,unit=1,user=self.user)

    def test_limit_shared_between_clients_and_expires(self):
        data={'username':self.user.username,'password':'incorrect'}
        for i in range(LIMIT):
            self.assertEqual(Client().post('/login/',data).status_code,200)
        key=bucket_for(self.user.username)
        self.assertEqual(AuthAttemptBucket.objects.get(pk=key).failures,LIMIT)
        blocked=Client().post('/login/',data|{'password':'Cobalt!River7-921'})
        self.assertEqual(blocked.status_code,429)
        self.assertGreater(int(blocked['Retry-After']),0)
        self.assertIn('no-store',blocked['Cache-Control'])
        AuthAttemptBucket.objects.filter(pk=key).update(window_started=timezone.now()-WINDOW-timedelta(seconds=1))
        c=Client()
        self.assertEqual(c.post('/login/',data|{'password':'Cobalt!River7-921'}).status_code,302)
        self.assertEqual(c.get('/me/').status_code,200)
        self.assertEqual(AuthAttemptBucket.objects.get(pk=key).failures,0)

    def test_unknown_username_has_same_failed_response(self):
        unknown='unknown-synthetic-throttle'
        self.assertEqual(Client().post('/login/',{'username':unknown,'password':'incorrect'}).status_code,200)
        key=bucket_for(unknown)
        self.assertEqual(AuthAttemptBucket.objects.get(pk=key).failures,1)
        self.assertEqual(bucket_for(unknown.upper()),key)
        self.assertEqual(bucket_for('  '+unknown+'  '),key)
        self.assertLess(key,16384)

    def test_login_limit_also_guards_password_change(self):
        self.client.force_login(self.user)
        key=bucket_for(self.user.username)
        AuthAttemptBucket.objects.create(bucket=key,window_started=timezone.now(),failures=LIMIT)
        result=self.client.post('/account/password/',{'old_password':'Cobalt!River7-921','new_password1':'Quartz-Lake!52z9','new_password2':'Quartz-Lake!52z9'})
        self.assertEqual(result.status_code,429)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Cobalt!River7-921'))
