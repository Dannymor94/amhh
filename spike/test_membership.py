from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from datetime import timedelta
from .models import Member,Invitation,MembershipDecision
from .membership import issue,register,decide,pending
from .services import Rejected

class MembershipFlow(TransactionTestCase):
    def setUp(self):
        self.rep=Member.objects.create(active=True,unit=1,role='unit_representative')
        self.other=Member.objects.create(active=True,unit=2,role='unit_representative')
    def test_invite_hash_one_use_and_scoped_approval(self):
        with self.assertRaises(Rejected): issue(self.rep.pk,2)
        token=issue(self.rep.pk,1)
        self.assertNotEqual(Invitation.objects.get().digest,token)
        m=register(token,'synthetic_candidate','Synthetic-only!493')
        self.assertFalse(m.active)
        with self.assertRaises(Rejected): register(token,'synthetic_duplicate','Synthetic-only!493')
        self.assertEqual(pending(self.other.pk),[])
        with self.assertRaises(Rejected): decide(self.other.pk,m.pk,True)
        self.assertTrue(self.client.login(username='synthetic_candidate',password='Synthetic-only!493'))
        self.assertEqual(self.client.get('/').status_code,404)
        decide(self.rep.pk,m.pk,True)
        self.assertEqual(self.client.get('/').status_code,200)
        self.assertEqual(MembershipDecision.objects.count(),1)
        self.assertEqual(pending(self.rep.pk),[])
    def test_expired_and_revoked_issuer(self):
        token=issue(self.rep.pk,1)
        Invitation.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(Rejected): register(token,'synthetic_expired','Synthetic-only!493')
        token=issue(self.rep.pk,1)
        self.rep.active=False
        self.rep.save()
        with self.assertRaises(Rejected): register(token,'synthetic_revoked','Synthetic-only!493')


    def test_outstanding_and_daily_invite_limits_scoped_per_issuer(self):
        from unittest.mock import patch
        from .membership import InvitationLimit,digest
        with patch('spike.membership.MAX_LIVE_INVITES',2),patch('spike.membership.MAX_DAILY_INVITES',3):
            first=issue(self.rep.pk,1);issue(self.rep.pk,1)
            with self.assertRaises(InvitationLimit): issue(self.rep.pk,1)
            issue(self.other.pk,2)
            register(first,'synthetic_quota_first','Synthetic-only!493')
            third=issue(self.rep.pk,1)
            register(third,'synthetic_quota_third','Synthetic-only!493')
            with self.assertRaises(InvitationLimit): issue(self.rep.pk,1)
            Invitation.objects.filter(issuer=self.rep).update(expires_at=timezone.now()+timedelta(days=5))
            issue(self.rep.pk,1)
        self.assertEqual(Invitation.objects.filter(issuer=self.rep).count(),4)

    def test_expired_unused_cleanup_bounded_and_preserves_admission(self):
        from .membership import prune_unused_invites,digest
        from .worker import run_tick
        first=issue(self.rep.pk,1)
        member=register(first,'synthetic_retained','Synthetic-only!493')
        decide(self.rep.pk,member.pk,True)
        unused=[issue(self.rep.pk,1) for _ in range(2)]
        fresh=issue(self.rep.pk,1)
        recently_expired=issue(self.rep.pk,1)
        now=timezone.now()
        Invitation.objects.filter(digest__in=[digest(first),*(digest(s) for s in unused)]).update(expires_at=now-timedelta(days=31))
        Invitation.objects.filter(digest=digest(recently_expired)).update(expires_at=now-timedelta(days=1))
        self.assertEqual(prune_unused_invites(now,limit=1),1)
        self.assertEqual(run_tick(clock=lambda:now,limit=1)['invites_pruned'],1)
        self.assertEqual(prune_unused_invites(now),0)
        self.assertEqual(Invitation.objects.count(),3)
        self.assertTrue(Invitation.objects.filter(used_by=member).exists())
        self.assertTrue(MembershipDecision.objects.filter(member=member,approved=True).exists())
        self.assertTrue(Invitation.objects.filter(digest=digest(fresh)).exists())
        with self.assertRaises(Rejected): register(unused[0],'synthetic_old','Synthetic-only!493')

    def test_invite_quota_http_is_explicit_and_does_not_issue_token(self):
        from unittest.mock import patch
        self.rep.user=get_user_model().objects.create_user(username='synthetic_quota_rep')
        self.rep.save(update_fields=['user'])
        self.client.force_login(self.rep.user)
        with patch('spike.membership.MAX_LIVE_INVITES',1):
            self.assertEqual(self.client.post('/membership/',{'unit':1}).status_code,200)
            response=self.client.post('/membership/',{'unit':1})
            self.assertContains(response,'Достигнут лимит приглашений',status_code=429)
            self.assertNotContains(response,'invitation-token',status_code=429)
        self.assertEqual(Invitation.objects.count(),1)

    def test_registration_link_and_manual_fallback_keep_approval(self):
        self.rep.user=get_user_model().objects.create_user(username='synthetic_link_rep')
        self.rep.save(update_fields=['user'])
        self.client.force_login(self.rep.user)
        invitation=self.client.post('/membership/',{'unit':1})
        token=invitation.context['token']
        self.assertContains(invitation,'http://testserver/signup/#invite='+token)
        self.assertEqual(invitation['Referrer-Policy'],'same-origin')
        self.client.logout()
        signup=self.client.get('/signup/')
        self.assertContains(signup,'Зарегистрироваться')
        self.assertEqual(signup['Referrer-Policy'],'same-origin')
        self.assertFalse(Invitation.objects.filter(used_by__isnull=False).exists())
        response=self.client.post('/signup/',{'token':token,'username':'synthetic_link_candidate','password1':'Synthetic-only!493','password2':'Synthetic-only!493'})
        self.assertContains(response,'Заявка на членство')
        member=Member.objects.get(user__username='synthetic_link_candidate')
        self.assertFalse(member.active)
        self.assertTrue(self.client.login(username='synthetic_link_candidate',password='Synthetic-only!493'))
        self.assertEqual(self.client.get('/').status_code,404)
        decide(self.rep.pk,member.pk,True)
        self.assertEqual(self.client.get('/').status_code,200)

    def test_registration_validation_retains_invite_not_password(self):
        token=issue(self.rep.pk,1)
        response=self.client.post('/signup/',{'token':token,'username':'synthetic_retry','password1':'Synthetic-only!493','password2':'Synthetic-other!494'})
        self.assertContains(response,token)
        self.assertNotContains(response,'Synthetic-only!493')
        self.assertNotContains(response,'Synthetic-other!494')
        self.assertFalse(Invitation.objects.filter(used_by__isnull=False).exists())
        self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(response['Referrer-Policy'],'same-origin')

    def test_invite_csrf_keeps_same_origin_and_rejects_hostile_origin(self):
        self.rep.user=get_user_model().objects.create_user(username='synthetic_origin_rep')
        self.rep.save(update_fields=['user'])
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.rep.user)
        page=client.get('/membership/')
        self.assertEqual(page['Referrer-Policy'],'same-origin')
        data={'unit':1,'csrfmiddlewaretoken':client.cookies['csrftoken'].value}
        self.assertEqual(client.post('/membership/',data,HTTP_ORIGIN='null').status_code,403)
        self.assertEqual(client.post('/membership/',data,HTTP_ORIGIN='https://invalid.example').status_code,403)
        self.assertEqual(Invitation.objects.count(),0)
        response=client.post('/membership/',data,HTTP_ORIGIN='http://testserver')
        self.assertEqual(response.status_code,200)
        self.assertEqual(Invitation.objects.count(),1)

    def test_own_admission_state_and_no_implicit_recovery(self):
        token=issue(self.rep.pk,1)
        member=register(token,'synthetic_status_candidate','Synthetic-only!493')
        self.assertEqual(self.client.get('/membership/status/').status_code,302)
        self.client.force_login(member.user)
        waiting=self.client.get('/membership/status/')
        self.assertContains(waiting,'Ожидает подтверждения')
        self.assertContains(waiting,'Мои данные и приватность')
        self.assertNotContains(waiting,'Заявка не одобрена')
        decide(self.rep.pk,member.pk,False)
        rejected=self.client.get('/membership/status/')
        self.assertContains(rejected,'Заявка не одобрена')
        self.assertNotContains(rejected,'Ожидает подтверждения')
        self.assertNotContains(rejected,'Проверить статус')
        self.assertEqual(self.client.get('/').status_code,404)
        self.assertEqual(self.client.get('/account/privacy/').status_code,200)
        other=register(issue(self.rep.pk,1),'synthetic_status_other','Synthetic-only!493')
        self.client.force_login(other.user)
        self.assertContains(self.client.get('/membership/status/'),'Ожидает подтверждения')
        self.assertNotContains(self.client.get('/membership/status/'),'Заявка не одобрена')
        decide(self.rep.pk,other.pk,True)
        self.assertEqual(self.client.get('/membership/status/').status_code,302)
        from .services import revoke_member
        revoke_member(self.rep.pk,other.pk)
        self.assertContains(self.client.get('/membership/status/'),'Доступ к сообществу недоступен')
        self.assertEqual(self.client.get('/').status_code,404)

    def test_one_click_representative_invite_and_tamper_denial(self):
        User=get_user_model()
        self.rep.user=User.objects.create_user(username='synthetic_quick_invite_rep')
        self.rep.save(update_fields=['user'])
        self.client.force_login(self.rep.user)
        self.assertContains(self.client.get('/more/'),'Пригласить участника и подтвердить заявки')
        self.assertContains(self.client.get('/membership/'),'Приглашение для вашего юнита 1')
        response=self.client.post('/membership/',{})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.context['token'])
        self.assertEqual(Invitation.objects.get().unit,1)
        self.assertEqual(self.client.post('/membership/',{'unit':2}).status_code,404)
        self.assertEqual(Invitation.objects.count(),1)
        ordinary=Member.objects.create(active=True,unit=1,user=User.objects.create_user(username='synthetic_quick_invite_ordinary'))
        self.client.force_login(ordinary.user)
        self.assertNotContains(self.client.get('/more/'),'Пригласить участника и подтвердить заявки')
        self.assertEqual(self.client.post('/membership/',{}).status_code,404)

    def test_central_admin_selects_unit_explicitly(self):
        admin=Member.objects.create(active=True,unit=1,role='central_admin',
            user=get_user_model().objects.create_user(username='synthetic_quick_invite_admin'))
        self.client.force_login(admin.user)
        response=self.client.post('/membership/',{})
        self.assertFalse(response.context['token'])
        self.assertFalse(Invitation.objects.exists())
        response=self.client.post('/membership/',{'unit':42})
        self.assertTrue(response.context['token'])
        self.assertEqual(Invitation.objects.get().unit,42)
