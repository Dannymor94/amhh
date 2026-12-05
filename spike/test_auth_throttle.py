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


    def test_locked_credential_guard_rejects_cached_pre_rotation_session(self):
        from django.contrib.auth import HASH_SESSION_KEY
        from django.test import RequestFactory
        from django.db import transaction
        from .credential_guard import locked_account
        from .services import Rejected
        request=RequestFactory().post('/account/password/')
        request.user=self.user
        request.session={HASH_SESSION_KEY:self.user.get_session_auth_hash()}
        with transaction.atomic():
            member,user=locked_account(request)
            self.assertEqual((member.pk,user.pk),(self.member.pk,self.user.pk))
        fresh=get_user_model().objects.get(pk=self.user.pk)
        fresh.set_password('Quartz-Lake!52z9')
        fresh.save(update_fields=['password'])
        # request.user intentionally still represents authentication before
        # credential rotation; the guarded check must use persisted state.
        with transaction.atomic():
            with self.assertRaises(Rejected): locked_account(request)

    def test_password_change_keeps_current_session_only_even_if_membership_revoked(self):
        from .models import RecoveryCode
        old=Client();old.force_login(self.user)
        self.client.force_login(self.user)
        self.member.active=False;self.member.save(update_fields=['active'])
        RecoveryCode.objects.create(member=self.member,digest='f'*64)
        result=self.client.post('/account/password/',{'old_password':'Cobalt!River7-921','new_password1':'Quartz-Lake!52z9','new_password2':'Quartz-Lake!52z9'})
        self.assertEqual(result.status_code,302)
        self.assertFalse(RecoveryCode.objects.exists())
        self.assertEqual(self.client.get('/account/privacy/').status_code,200)
        self.assertEqual(old.get('/account/privacy/').status_code,404)
        self.assertEqual(self.client.get('/me/').status_code,404)
