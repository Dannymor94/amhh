from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase,override_settings
from django.urls import reverse
from unittest.mock import patch
from .models import Member,Notification,AdminAction
from . import self_registration as service
from .services import Rejected
from .policy import can_verify
from .privacy import export_section

PASSWORD='Synthetic-test-only!63'

class SelfRegistrationTests(TransactionTestCase):
    def setUp(self):
        User=get_user_model()
        self.admin=Member.objects.create(active=True,unit=1,role='central_admin',user=User.objects.create_user(username='synthetic_signup_admin'))
        self.rep=Member.objects.create(active=True,unit=1,role='unit_representative',user=User.objects.create_user(username='synthetic_signup_rep'))
        self.data={'first_name':'Тестовый участник','username':'synthetic_self_candidate','password1':PASSWORD,'password2':PASSWORD}

    def signup(self):
        response=self.client.post('/register/',self.data)
        self.assertRedirects(response,reverse('personal_feed'))
        return Member.objects.get(user__username=self.data['username'])

    def test_password_requirements_visible_before_entry(self):
        from django.contrib.auth.password_validation import password_validators_help_texts
        from django.utils.html import escape
        response=self.client.get('/register/')
        self.assertEqual(response.status_code,200)
        html=response.content.decode(response.charset)
        start=html.index('id="id_password1_helptext"')
        end=html.index('id="id_password1"')
        self.assertLess(start,end)
        hints=html[start:end]
        for requirement in password_validators_help_texts():
            self.assertIn(str(escape(requirement)),hints)
        self.assertIn('Не более 1024 символов.',hints)
        self.assertContains(response,'aria-describedby="id_password1_helptext"')
        self.assertEqual(html.count('id="id_password1_helptext"'),1)

    def test_password_mismatch_no_account_or_notice(self):
        response=self.client.post('/register/',dict(self.data,password2='Synthetic-different!42'))
        self.assertEqual(response.status_code,200)
        self.assertFalse(Member.objects.filter(user__username=self.data['username']).exists())
        self.assertFalse(Notification.objects.filter(kind='new_member').exists())
        self.assertNotContains(response,PASSWORD)
        with self.assertRaises(Rejected):
            service.register('Synthetic','synthetic_direct_mismatch',PASSWORD,'different')

    def test_immediate_access_and_exact_notice(self):
        member=self.signup()
        self.assertTrue(member.active)
        self.assertEqual(member.role,'member')
        self.assertEqual(member.unit,0)
        self.assertIsNone(member.registration_reviewed_at)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(self.client.get('/listings/new/').status_code,200)
        self.assertEqual(self.client.get('/operations/').status_code,404)
        self.assertEqual(self.client.get('/membership/new/').status_code,404)
        self.assertEqual(Notification.objects.filter(kind='new_member',object_id=member.pk).count(),1)
        self.assertTrue(Notification.objects.filter(member=self.admin,kind='new_member',object_id=member.pk).exists())
        self.assertFalse(Notification.objects.filter(member=self.rep,kind='new_member').exists())
        self.assertEqual(self.client.post('/register/',self.data).status_code,302)
        anonymous=Client()
        self.assertEqual(anonymous.post('/register/',self.data).status_code,200)
        self.assertEqual(Member.objects.filter(user__username=self.data['username']).count(),1)
        self.assertEqual(Notification.objects.filter(kind='new_member').count(),1)
        self.assertEqual(export_section(member.user_id,'account',0)['rows'][0]['first_name'],'Тестовый участник')

    def test_review_and_revoke_separate_from_access(self):
        member=self.signup()
        url=reverse('registration_review',args=[member.pk])
        checked=reverse('registration_checked',args=[member.pk])
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(checked).status_code,404)
        rep_client=Client()
        rep_client.force_login(self.rep.user)
        self.assertEqual(rep_client.get(url).status_code,404)
        self.assertEqual(rep_client.post(checked).status_code,404)
        admin_client=Client()
        admin_client.force_login(self.admin.user)
        self.assertContains(admin_client.get('/inbox/'),'Новый участник зарегистрировался')
        notice=Notification.objects.get(member=self.admin,kind='new_member')
        self.assertRedirects(admin_client.post(reverse('notification_open',args=[notice.pk])),url)
        self.assertContains(admin_client.get(url),'Тестовый участник')
        self.assertContains(admin_client.get('/membership/new/'),'Тестовый участник')
        for _ in range(2):
            self.assertRedirects(admin_client.post(checked),url)
        member.refresh_from_db()
        self.assertTrue(member.active)
        self.assertIsNotNone(member.registration_reviewed_at)
        self.assertEqual(AdminAction.objects.filter(action='registration_reviewed',object_id=member.pk).count(),1)
        self.assertNotContains(admin_client.get('/membership/new/'),'Тестовый участник')
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(rep_client.post(reverse('membership_revoke',args=[member.pk]),{'confirm':'revoke'}).status_code,404)
        self.assertEqual(admin_client.post(reverse('membership_revoke',args=[member.pk]),{'confirm':'revoke'}).status_code,302)
        self.assertEqual(self.client.get('/').status_code,404)
        self.assertFalse(can_verify(True,'unit_representative',0,0))

    def test_csrf_and_proxy_header_required(self):
        client=Client(enforce_csrf_checks=True)
        self.assertEqual(client.post('/register/',self.data).status_code,403)
        client.get('/register/')
        data=dict(self.data,csrfmiddlewaretoken=client.cookies['csrftoken'].value)
        with override_settings(REQUIRE_SIGNUP_PROXY_IP=True):
            self.assertEqual(client.post('/register/',data).status_code,503)
            self.assertEqual(client.post('/register/',data,HTTP_X_AMHH_CLIENT_IP='not-an-ip').status_code,503)
            self.assertFalse(Notification.objects.filter(kind='new_member').exists())
            self.assertEqual(client.post('/register/',data,HTTP_X_AMHH_CLIENT_IP='192.0.2.21').status_code,302)

    def test_ip_and_daily_limits(self):
        bad=dict(self.data,password2='mismatch')
        for _ in range(6):
            self.assertEqual(self.client.post('/register/',bad,REMOTE_ADDR='192.0.2.30').status_code,200)
        self.assertEqual(self.client.post('/register/',self.data,REMOTE_ADDR='192.0.2.30').status_code,429)
        with patch.object(service,'DAILY_LIMIT',0):
            self.assertEqual(self.client.post('/register/',self.data,REMOTE_ADDR='192.0.2.31').status_code,503)
        self.assertFalse(Notification.objects.filter(kind='new_member').exists())

    def test_notification_failure_rolls_back(self):
        with patch.object(service,'notify',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):
                service.register('Synthetic',self.data['username'],PASSWORD,PASSWORD)
        self.assertFalse(get_user_model().objects.filter(username=self.data['username']).exists())
        self.assertFalse(Notification.objects.filter(kind='new_member').exists())

    def test_policy_evidence_independent_of_invitation(self):
        from .admission_policy import current
        policy={'version':'synthetic-v1','rules':'Synthetic rules','privacy_notice':'Synthetic notice','age_policy':'adult-only'}
        with override_settings(MVP_ADMISSION_REQUIRED=True,MVP_ADMISSION_POLICY=policy):
            self.assertEqual(self.client.post('/register/',self.data).status_code,200)
            self.assertFalse(Notification.objects.filter(kind='new_member').exists())
            data=dict(self.data,policy_digest=current()['digest'],rules='on',notice='on',adult='on')
            self.assertEqual(self.client.post('/register/',data).status_code,302)
            member=Member.objects.get(user__username=self.data['username'])
            self.assertEqual(member.registration_policy_digest,current()['digest'])
            self.assertTrue(member.registration_adult_declared)

    def test_concurrent_duplicate_creates_one_account_and_notice(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections,connection
        from django.core.exceptions import ValidationError
        barrier=Barrier(2)
        def attempt():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    service.register('Synthetic race','synthetic_signup_race',PASSWORD,PASSWORD)
                    return 'created'
                except (Rejected,ValidationError):
                    return 'refused'
            finally:
                connection.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(lambda _:attempt(),range(2)))
        self.assertCountEqual(outcomes,['created','refused'])
        member=Member.objects.get(user__username='synthetic_signup_race')
        self.assertEqual(Notification.objects.filter(kind='new_member',object_id=member.pk).count(),1)
