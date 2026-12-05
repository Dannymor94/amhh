from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase
from django.utils import timezone
from .models import Member,Profile,Skill,Listing,Message,PrivacyRequest
from .services import apply,accept
from .privacy import export_section
PASSWORD='Cobalt!River7-921'
URL='/account/privacy/'

class PrivacyTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_priv_a',password=PASSWORD))
        self.b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_priv_b',password=PASSWORD))
        self.admin=Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_priv_admin',password=PASSWORD))
        self.client.force_login(self.a.user)

    def test_self_export_is_bounded_and_excludes_other_people_and_secrets(self):
        p=Profile.objects.create(member=self.a,headline='Own profile')
        p.skills.add(Skill.objects.create(name='python'))
        self.assertEqual(export_section(self.a.user_id,'profile',0)['rows'][0]['skills'],['python'])
        listing=Listing.objects.create(owner=self.b,expires_at=timezone.now()+timedelta(days=1))
        agreement=accept(apply(listing.pk,self.a.pk).pk,self.b.pk)
        own=[Message(agreement=agreement,sender=self.a,nonce=uuid4(),body=f'Own {i}') for i in range(101)]
        Message.objects.bulk_create(own)
        Message.objects.create(agreement=agreement,sender=self.b,nonce=uuid4(),body='OTHER-PRIVATE')
        data={'operation':'export','section':'messages','after':0,'password':PASSWORD,'member_id':self.b.pk}
        response=self.client.post(URL,data)
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.json()['rows']),100)
        self.assertNotContains(response,'OTHER-PRIVATE')
        self.assertNotContains(response,'nonce')
        self.assertIn('no-store',response['Cache-Control'])
        self.assertIn('attachment',response['Content-Disposition'])
        after=response.json()['next_after']
        self.assertEqual(len(self.client.post(URL,data|{'after':after}).json()['rows']),1)
        self.assertIsNone(self.client.post(URL,data|{'after':after}).json()['next_after'])
        account=self.client.post(URL,data|{'section':'account'}).json()
        self.assertNotIn('password',account['rows'][0])
        self.assertEqual(account['rows'][0]['member_id'],self.a.pk)
        self.a.active=False;self.a.save(update_fields=['active'])
        self.assertEqual(self.client.post(URL,data).status_code,200)
        self.assertEqual(self.client.get('/me/').status_code,404)

    def test_request_intake_idempotence_scoped_queue_and_cancel(self):
        data={'operation':'request','action':'request','password':PASSWORD}
        self.assertEqual(self.client.post(URL,data).status_code,302)
        self.assertEqual(self.client.post(URL,data).status_code,302)
        row=PrivacyRequest.objects.get()
        self.assertEqual(row.status,'requested')
        self.assertEqual(self.client.get('/operations/privacy/').status_code,404)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.post(URL,data|{'action':'cancel','request_id':row.pk}).status_code,404)
        self.client.force_login(self.admin.user)
        self.assertContains(self.client.get('/operations/privacy/'),f'Запрос №{row.pk}')
        self.assertEqual(self.client.post(f'/operations/privacy/{row.pk}/acknowledge/').status_code,302)
        row.refresh_from_db()
        self.assertEqual(row.status,'acknowledged')
        self.assertEqual(row.acknowledged_by_id,self.admin.pk)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post(URL,data|{'action':'cancel','request_id':row.pk}).status_code,302)
        row.refresh_from_db()
        self.assertEqual(row.status,'cancelled')
        self.assertEqual(self.client.post(URL,data).status_code,302)
        self.assertEqual(PrivacyRequest.objects.count(),2)
        self.a.refresh_from_db()
        self.assertTrue(self.a.active)

    def test_post_requires_csrf_and_current_password(self):
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.get(URL).status_code,404)
        c.force_login(self.a.user)
        c.get(URL)
        data={'operation':'request','action':'request','password':PASSWORD}
        self.assertEqual(c.post(URL,data).status_code,403)
        token=c.cookies['csrftoken'].value
        self.assertEqual(c.post(URL,data|{'password':'wrong'},HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertFalse(PrivacyRequest.objects.exists())
        self.assertEqual(c.post(URL,data,HTTP_X_CSRFTOKEN=token).status_code,302)


    def test_export_rechecks_session_after_credential_rotation(self):
        from django.contrib.auth import HASH_SESSION_KEY
        from django.test import RequestFactory
        from django.db import transaction
        from .privacy_views import verified
        request=RequestFactory().post(URL)
        request.user=self.a.user
        request.session={HASH_SESSION_KEY:self.a.user.get_session_auth_hash()}
        fresh=get_user_model().objects.get(pk=self.a.user_id)
        fresh.set_password('Quartz-Lake!52z9');fresh.save(update_fields=['password'])
        with transaction.atomic():
            self.assertFalse(verified(request,'Quartz-Lake!52z9'))
        request.user=fresh
        request.session[HASH_SESSION_KEY]=fresh.get_session_auth_hash()
        with transaction.atomic():
            self.assertTrue(verified(request,'Quartz-Lake!52z9'))
