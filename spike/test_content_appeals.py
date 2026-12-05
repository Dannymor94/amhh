from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,Listing,AdminAction
from .moderation import report,decide
from .content_appeals import submit,resolve
from .community import route_tickets,close_ticket
from .ticket_handoff import transfer
from .services import Rejected

class ContentAppealTests(TransactionTestCase):
    def person(self,name,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,support_until=timezone.now()+timedelta(hours=1) if role=='central_admin' else None,user=get_user_model().objects.create_user(username='synthetic_cappeal_'+name))
    def setUp(self):
        self.owner=self.person('owner');self.reporter=self.person('reporter','central_admin')
        self.original=self.person('original','central_admin');self.independent=self.person('independent','central_admin')
        self.listing=Listing.objects.create(owner=self.owner,title='Synthetic target',description='Current visible content',expires_at=timezone.now()+timedelta(days=2))
        self.source=report(self.reporter.pk,'listing',self.listing.pk,'PRIVATE REPORT')
        self.source.ticket.assignee=self.original;self.source.ticket.save(update_fields=['assignee'])
        decide(self.original.pk,self.source.pk,'hide',0,'Original decision')
        self.listing.refresh_from_db()
    def test_owner_appeal_independent_restore_and_scope(self):
        with self.assertRaises(Rejected): submit(self.reporter.pk,self.source.pk,'Forbidden')
        self.client.force_login(self.owner.user)
        self.assertNotContains(self.client.get('/moderation/mine/'),'PRIVATE REPORT')
        case=submit(self.owner.pk,self.source.pk,'Owner requests review')
        with self.assertRaises(Rejected): submit(self.owner.pk,self.source.pk,'Repeat')
        with self.assertRaises(Rejected): decide(self.original.pk,self.source.pk,'restore',1,'Pending appeal')
        route_tickets()
        case.ticket.refresh_from_db()
        self.assertEqual(case.ticket.assignee_id,self.independent.pk)
        with self.assertRaises(Rejected): transfer(self.independent.pk,case.ticket_id,self.reporter.pk,0,'Conflict')
        with self.assertRaises(Rejected): close_ticket(self.independent.pk,case.ticket_id)
        with self.assertRaises(Rejected): resolve(self.original.pk,case.pk,'restored',1,'Conflict')
        self.client.force_login(self.independent.user)
        response=self.client.get(f'/operations/content-appeal/{case.pk}/')
        self.assertContains(response,'Current visible content')
        self.assertNotContains(response,'PRIVATE REPORT')
        with self.assertRaises(Rejected): resolve(self.independent.pk,case.pk,'restored',0,'Stale')
        self.assertEqual(self.client.post(f'/operations/content-appeal/{case.pk}/',{'decision':'restored','revision':1,'reason':'Independent decision'}).status_code,302)
        self.listing.refresh_from_db()
        self.assertFalse(self.listing.moderation_hidden)
        self.assertEqual(AdminAction.objects.filter(action='content_appeal_reviewed').count(),1)
        self.assertNotContains(self.client.get(f'/operations/content-appeal/{case.pk}/'),'Current visible content')
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get('/moderation/mine/'),'Ограничение снято')
        with self.assertRaises(Rejected): resolve(self.independent.pk,case.pk,'restored',2,'Replay')
    def test_restore_does_not_override_archive(self):
        case=submit(self.owner.pk,self.source.pk,'Synthetic review')
        route_tickets()
        self.listing.status='archived';self.listing.revision+=1;self.listing.save()
        self.client.force_login(self.independent.user)
        self.assertNotContains(self.client.get(f'/operations/content-appeal/{case.pk}/'),'Current visible content')
        resolve(self.independent.pk,case.pk,'restored',self.listing.revision,'Remove moderation only')
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.status,'archived')
        self.assertFalse(self.listing.moderation_hidden)


    def test_independent_uphold_cannot_be_reversed_by_original_moderator(self):
        case=submit(self.owner.pk,self.source.pk,'Synthetic appeal')
        route_tickets()
        resolve(self.independent.pk,case.pk,'upheld',self.listing.revision,'Independent uphold')
        with self.assertRaises(Rejected): decide(self.original.pk,self.source.pk,'restore',self.listing.revision,'Override')
        self.listing.refresh_from_db();self.source.refresh_from_db()
        self.assertTrue(self.listing.moderation_hidden)
        self.assertIsNone(self.source.restored_at)
        self.client.force_login(self.original.user)
        response=self.client.get(f'/operations/content/{self.source.pk}/')
        self.assertContains(response,'Первоначальный модератор не может отменить')
        self.assertNotContains(response,'Снять ограничение модерации')
        with self.assertRaises(Rejected): submit(self.owner.pk,self.source.pk,'Repeat')
