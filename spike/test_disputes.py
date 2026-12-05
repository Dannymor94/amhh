from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,AgreementDispute,Notification,Review
from .services import apply,accept,confirm,Rejected
from .community import route_tickets,close_ticket
from .conversations import review
from .disputes import open_dispute,resolve

class DisputeFlow(TransactionTestCase):
    def setUp(self):
        self.a=Member.objects.create(active=True,unit=1,role='central_admin',support_until=timezone.now()+timedelta(hours=1))
        self.b=Member.objects.create(active=True,unit=2,role='central_admin',support_until=timezone.now()+timedelta(hours=1))
        self.mod=Member.objects.create(active=True,unit=1,role='central_admin',support_until=timezone.now()+timedelta(hours=1))
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        self.agreement=accept(apply(l.pk,self.b.pk).pk,self.a.pk)
    def test_freeze_and_resume_requires_fresh_evidence(self):
        a=self.agreement
        confirm(a.pk,self.a.pk,1)
        dispute=open_dispute(self.b.pk,a.pk,1,'Synthetic dispute')
        with self.assertRaises(Rejected): confirm(a.pk,self.b.pk,2)
        with self.assertRaises(Rejected): review(a.pk,self.a.pk,5,'premature')
        self.assertEqual(route_tickets(),1)
        dispute.ticket.refresh_from_db()
        self.assertEqual(dispute.ticket.assignee_id,self.mod.pk)
        with self.assertRaises(Rejected): close_ticket(self.mod.pk,dispute.ticket_id)
        with self.assertRaises(Rejected): resolve(self.a.pk,dispute.ticket_id,'resume','conflict')
        row=resolve(self.mod.pk,dispute.ticket_id,'resume','Synthetic decision')
        self.assertEqual((row.status,row.revision),('active',3))
        self.assertEqual(confirm(a.pk,self.b.pk,3).status,'active')
        self.assertEqual(confirm(a.pk,self.a.pk,3).status,'completed')
        dispute.refresh_from_db()
        self.assertEqual((dispute.status,dispute.resolver_id),('resolved',self.mod.pk))
    def test_cancel_is_not_completion_and_not_replayed(self):
        a=self.agreement
        dispute=open_dispute(self.a.pk,a.pk,1,'Synthetic')
        route_tickets()
        row=resolve(self.mod.pk,dispute.ticket_id,'cancel','Synthetic')
        self.assertEqual(row.status,'cancelled')
        with self.assertRaises(Rejected): resolve(self.mod.pk,dispute.ticket_id,'resume','replay')
        with self.assertRaises(Rejected): confirm(a.pk,self.a.pk,row.revision)
        self.assertEqual(Notification.objects.filter(kind='completed').count(),0)
        self.assertEqual(AgreementDispute.objects.count(),1)
