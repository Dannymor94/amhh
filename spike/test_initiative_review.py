from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,InitiativeAcceptance,InitiativeReviewGrant,AdminAction
from .community import propose,publish_task
from .services import apply,accept,confirm,Rejected,revoke_member
from .initiative_review import grant_review,revoke_review,assess

class InitiativeReviewTests(TransactionTestCase):
    def member(self,n,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,user=get_user_model().objects.create_user(username='synthetic_review_'+n))
    def setUp(self):
        self.author=self.member('author')
        self.owner=self.member('owner','central_admin')
        self.worker=self.member('worker')
        self.reviewer=self.member('reviewer')
        self.other=self.member('other','central_admin')
        self.item=propose(self.author.pk,'Idea','Synthetic')
        l=publish_task(self.owner.pk,self.item.pk,'Synthetic public reason')
        self.agreement=accept(apply(l.pk,self.worker.pk).pk,self.owner.pk)
    def finish(self):
        confirm(self.agreement.pk,self.owner.pk,1)
        confirm(self.agreement.pk,self.worker.pk,1)
    def test_scoped_grant_and_independent_acceptance(self):
        pk=self.item.pk
        with self.assertRaises(Rejected): grant_review(self.owner.pk,pk,self.reviewer.pk,7)
        self.finish()
        for person in (self.author,self.worker,self.owner):
            with self.assertRaises(Rejected): grant_review(self.other.pk,pk,person.pk,7)
        with self.assertRaises(Rejected): grant_review(self.reviewer.pk,pk,self.worker.pk,7)
        grant=grant_review(self.owner.pk,pk,self.reviewer.pk,7)
        self.client.force_login(self.reviewer.user)
        self.assertContains(self.client.get('/inbox/'),'Назначена независимая приёмка задачи')
        self.client.force_login(self.worker.user)
        self.assertNotContains(self.client.get('/inbox/'),'Назначена независимая приёмка задачи')
        with self.assertRaises(Rejected): assess(self.author.pk,pk,grant.pk,'accepted','No')
        with self.assertRaises(Rejected): assess(self.reviewer.pk,pk,0,'accepted','No')
        with self.assertRaises(Rejected): assess(self.owner.pk,pk,0,'accepted','No')
        result=assess(self.reviewer.pk,pk,grant.pk,'accepted','Synthetic evidence reviewed')
        self.assertEqual(result.grant_id,grant.pk)
        with self.assertRaises(Rejected): assess(self.reviewer.pk,pk,grant.pk,'accepted','Replay')
        self.assertEqual(InitiativeAcceptance.objects.count(),1)
        self.reviewer.refresh_from_db()
        self.assertEqual(self.reviewer.role,'member')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status,'completed')
        self.assertEqual(AdminAction.objects.filter(action='initiative_result_reviewed').count(),1)
    def test_expiry_revocation_and_grantor_role(self):
        self.finish()
        pk=self.item.pk
        grant=grant_review(self.owner.pk,pk,self.reviewer.pk,7)
        InitiativeReviewGrant.objects.filter(pk=grant.pk).update(expires_at=timezone.now()-timedelta(seconds=1))
        with self.assertRaises(Rejected): assess(self.reviewer.pk,pk,grant.pk,'accepted','Expired')
        revoke_review(self.other.pk,pk,grant.pk)
        grant2=grant_review(self.owner.pk,pk,self.reviewer.pk,7)
        self.owner.role='member'; self.owner.save(update_fields=['role'])
        with self.assertRaises(Rejected): assess(self.reviewer.pk,pk,grant2.pk,'accepted','Grantor lost authority')
        revoke_review(self.other.pk,pk,grant2.pk)
        grant3=grant_review(self.other.pk,pk,self.reviewer.pk,7)
        revoke_member(self.other.pk,self.reviewer.pk)
        with self.assertRaises(Rejected): assess(self.reviewer.pk,pk,grant3.pk,'accepted','Revoked')
    def test_http_and_no_release_authority(self):
        self.finish()
        pk=self.item.pk
        url=f'/community/initiative/{pk}/review/'
        self.client.force_login(self.author.user)
        self.assertNotContains(self.client.get(url),'Зафиксировать решение')
        self.assertEqual(self.client.post(url,{'action':'review','grant_id':0,'decision':'accepted','reason':'No'}).status_code,404)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.other.user)
        self.assertContains(c.get(url),'Зафиксировать решение')
        data={'action':'review','grant_id':0,'decision':'changes_requested','reason':'Synthetic follow-up'}
        self.assertEqual(c.post(url,data).status_code,403)
        token=c.cookies['csrftoken'].value
        self.assertEqual(c.post(url,data,HTTP_X_CSRFTOKEN=token).status_code,302)
        self.assertContains(c.get(url),'Нужны доработки')
