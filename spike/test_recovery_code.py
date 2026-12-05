from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase
from .models import Member,RecoveryCode
from .services import revoke_member

OLD='Cobalt!River7-921'
NEW='Quartz-Lake!52z9'
ISSUE='/account/recovery-code/'
RECOVER='/account/recover/'

class RecoveryCodeTests(TransactionTestCase):
    def setUp(self):
        self.user=get_user_model().objects.create_user(username='synthetic_recovery',password=OLD)
        self.member=Member.objects.create(active=True,unit=2,user=self.user)

    def issue(self,client):
        response=client.post(ISSUE,{'current_password':OLD})
        self.assertEqual(response.status_code,200)
        code=response.context['recovery_code']
        self.assertEqual(len(code),43)
        self.assertNotEqual(RecoveryCode.objects.get(member=self.member).digest,code)
        self.assertIn('no-store',response['Cache-Control'])
        return code

    def data(self,code,**extra):
        return {'username':self.user.username,'code':code,'new_password1':NEW,'new_password2':NEW}|extra

    def test_issue_requires_current_password_and_csrf(self):
        self.assertEqual(self.client.get(ISSUE).status_code,404)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.user)
        self.assertEqual(c.get(ISSUE).status_code,200)
        self.assertEqual(c.post(ISSUE,{'current_password':OLD}).status_code,403)
        token=c.cookies['csrftoken'].value
        bad=c.post(ISSUE,{'current_password':'wrong'},HTTP_X_CSRFTOKEN=token)
        self.assertEqual(bad.status_code,200)
        self.assertFalse(RecoveryCode.objects.exists())
        response=c.post(ISSUE,{'current_password':OLD},HTTP_X_CSRFTOKEN=token)
        self.assertIn('recovery_code',response.context)
        self.assertNotContains(c.get(ISSUE),response.context['recovery_code'])

    def test_rotation_single_use_and_session_invalidation(self):
        self.client.force_login(self.user)
        first=self.issue(self.client)
        second=self.issue(self.client)
        self.assertNotEqual(first,second)
        outsider=Client()
        self.assertEqual(outsider.post(RECOVER,self.data(first)).status_code,200)
        self.assertTrue(RecoveryCode.objects.exists())
        self.assertRedirects(outsider.post(RECOVER,self.data(second)),'/login/')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))
        self.assertFalse(RecoveryCode.objects.exists())
        self.assertEqual(self.client.get('/me/').status_code,404)
        self.assertEqual(outsider.post(RECOVER,self.data(second)).status_code,200)
        self.assertEqual(outsider.post('/login/',{'username':self.user.username,'password':NEW}).status_code,302)

    def test_invalid_new_password_does_not_consume_code_and_revocation_does(self):
        self.client.force_login(self.user)
        code=self.issue(self.client)
        response=Client().post(RECOVER,self.data(code,new_password1='short',new_password2='short'))
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.context['form'].errors)
        self.assertTrue(RecoveryCode.objects.exists())
        rep=Member.objects.create(active=True,unit=2,role='unit_representative')
        revoke_member(rep.pk,self.member.pk)
        self.assertFalse(RecoveryCode.objects.exists())
        self.assertEqual(Client().post(RECOVER,self.data(code)).status_code,200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))

    def test_password_change_invalidates_code(self):
        self.client.force_login(self.user)
        code=self.issue(self.client)
        data={'old_password':OLD,'new_password1':NEW,'new_password2':NEW}
        self.assertEqual(self.client.post('/account/password/',data).status_code,302)
        self.assertFalse(RecoveryCode.objects.exists())
        self.assertEqual(Client().post(RECOVER,self.data(code)).status_code,200)

    def test_recovery_requires_csrf(self):
        self.client.force_login(self.user)
        code=self.issue(self.client)
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.post(RECOVER,self.data(code)).status_code,403)
        self.assertTrue(RecoveryCode.objects.exists())
