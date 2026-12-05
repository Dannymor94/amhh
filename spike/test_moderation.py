from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Profile,AdminAction
from .moderation import report,decide
from .community import route_tickets,close_ticket
from .services import apply,accept,Rejected
from .lifecycle import transition
from .contacts import send_request

class ModerationTests(TransactionTestCase):
    def person(self,name,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,support_until=timezone.now()+timedelta(hours=1) if role=='central_admin' else None,user=get_user_model().objects.create_user(username='synthetic_mod_'+name))
    def setUp(self):
        self.owner=self.person('owner')
        self.reporter=self.person('reporter')
        self.mod=self.person('admin','central_admin')
        self.outsider=self.person('outsider','central_admin')
    def test_listing_hide_restore_and_agreement_preserved(self):
        row=Listing.objects.create(owner=self.owner,title='Unique synthetic listing',description='Original',expires_at=timezone.now()+timedelta(days=2),capacity=2)
        agreement=accept(apply(row.pk,self.reporter.pk).pk,self.owner.pk)
        case=report(self.reporter.pk,'listing',row.pk,'Synthetic report')
        self.assertEqual(report(self.reporter.pk,'listing',row.pk,'Again').pk,case.pk)
        route_tickets()
        with self.assertRaises(Rejected): close_ticket(self.mod.pk,case.ticket_id)
        with self.assertRaises(Rejected): decide(self.outsider.pk,case.pk,'hide',0,'Unauthorized')
        self.client.force_login(self.mod.user)
        self.assertContains(self.client.get(f'/operations/content/{case.pk}/'),'Original')
        decide(self.mod.pk,case.pk,'hide',0,'Synthetic decision')
        row.refresh_from_db()
        self.assertTrue(row.moderation_hidden)
        with self.assertRaises(Rejected): transition(self.owner.pk,row.pk,row.revision,'renew')
        with self.assertRaises(Rejected): apply(row.pk,self.outsider.pk)
        self.client.force_login(self.reporter.user)
        self.assertEqual(self.client.get(f'/listings/{row.pk}/').status_code,404)
        self.assertNotContains(self.client.get('/'),'Unique synthetic listing')
        self.assertEqual(self.client.get(f'/operations/content/{case.pk}/').status_code,404)
        agreement.refresh_from_db()
        self.assertEqual((agreement.status,agreement.terms),('active','Original'))
        decide(self.mod.pk,case.pk,'restore',row.revision,'Synthetic review')
        self.assertEqual(self.client.get(f'/listings/{row.pk}/').status_code,200)
        with self.assertRaises(Rejected): decide(self.mod.pk,case.pk,'restore',row.revision+1,'Replay')
        self.assertEqual(AdminAction.objects.filter(action__in=['content_hidden','content_restored']).count(),2)
    def test_profile_hidden_blocks_contact_and_visibility(self):
        profile=Profile.objects.create(member=self.owner,headline='Synthetic profile',discoverable=True,contact_opt_in=True)
        case=report(self.reporter.pk,'profile',profile.pk,'Synthetic')
        route_tickets()
        decide(self.mod.pk,case.pk,'hide',profile.revision,'Synthetic')
        self.client.force_login(self.reporter.user)
        self.assertEqual(self.client.get(f'/profiles/{profile.pk}/').status_code,404)
        with self.assertRaises(Rejected): send_request(self.reporter.pk,profile.pk,'No')
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get(f'/profiles/{profile.pk}/'),'Профиль скрыт модератором')
