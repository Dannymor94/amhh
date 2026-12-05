from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,Listing,TermsRevision,AdminAction
from .services import apply,accept,propose_terms,confirm,Rejected
from .disputes import open_dispute,resolve
from .community import route_tickets

class MemberLifecycleTests(TransactionTestCase):
    def person(self,name,role='member',unit=1):
        return Member.objects.create(active=True,role=role,unit=unit,user=get_user_model().objects.create_user(username='synthetic_life_'+name))
    def test_scoped_revoke_and_stranded_agreement(self):
        rep=self.person('rep','unit_representative')
        admin=self.person('admin','central_admin')
        admin.support_until=timezone.now()+timedelta(hours=1);admin.save()
        target=self.person('target')
        other=self.person('other',unit=2)
        listing=Listing.objects.create(owner=other,description='Old',expires_at=timezone.now()+timedelta(days=1))
        agreement=accept(apply(listing.pk,target.pk).pk,other.pk)
        propose_terms(agreement.pk,target.pk,1,'New')
        self.client.force_login(rep.user)
        self.assertContains(self.client.get('/membership/managed/'),'synthetic_life_target')
        self.assertNotContains(self.client.get('/membership/managed/'),'synthetic_life_other')
        self.assertEqual(self.client.post(f'/membership/{other.pk}/revoke/',{'confirm':'revoke'}).status_code,404)
        self.assertEqual(self.client.post(f'/membership/{target.pk}/revoke/',{}).status_code,404)
        self.assertEqual(self.client.post(f'/membership/{target.pk}/revoke/',{'confirm':'revoke'}).status_code,302)
        self.assertTrue(AdminAction.objects.filter(action='membership_revoked',object_id=target.pk).exists())
        self.client.force_login(target.user)
        self.assertEqual(self.client.get('/me/').status_code,404)
        with self.assertRaises(Rejected): open_dispute(target.pk,agreement.pk,2,'Forbidden')
        self.client.force_login(other.user)
        self.assertContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),'Передать на рассмотрение')
        self.assertEqual(self.client.post(f'/agreements/{agreement.pk}/action/',{'action':'dispute','revision':2,'reason':'Synthetic review'}).status_code,302)
        agreement.refresh_from_db()
        self.assertEqual(agreement.status,'disputed')
        self.assertEqual(TermsRevision.objects.get(agreement=agreement).status,'declined')
        with self.assertRaises(Rejected): confirm(agreement.pk,other.pk,agreement.revision)
        route_tickets()
        ticket=agreement.agreementdispute_set.get().ticket
        ticket.refresh_from_db()
        self.assertEqual(ticket.assignee_id,admin.pk)
        with self.assertRaises(Rejected): resolve(admin.pk,ticket.pk,'resume','Forbidden')
        self.assertEqual(resolve(admin.pk,ticket.pk,'cancel','Synthetic independent decision').status,'cancelled')
