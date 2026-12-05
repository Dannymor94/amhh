from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,SupportTicket,TicketAppeal,AdminAction,Listing
from .community import report,route_tickets,close_ticket
from .appeals import submit,resolve,escalate_due
from .services import apply,accept,Rejected
from .disputes import open_dispute,resolve as resolve_dispute

class AppealTests(TransactionTestCase):
    def member(self,n,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,support_until=timezone.now()+timedelta(hours=8) if role=='central_admin' else None,user=get_user_model().objects.create_user(username='synthetic_appeal_'+n))
    def setUp(self):
        self.a=self.member('author')
        self.mod=self.member('first','central_admin')
        self.other=self.member('second','central_admin')
        self.outsider=self.member('outsider')
    def test_independent_appeal_and_no_replay(self):
        source=report(self.a.pk,'complaint','PRIVATE-ORIGINAL')
        route_tickets()
        source.refresh_from_db()
        self.assertEqual(source.assignee_id,self.mod.pk)
        close_ticket(self.mod.pk,source.pk)
        with self.assertRaises(Rejected): submit(self.outsider.pk,source.pk,'Other')
        case=submit(self.a.pk,source.pk,'PRIVATE-APPEAL')
        with self.assertRaises(Rejected): submit(self.a.pk,source.pk,'Duplicate')
        route_tickets()
        case.ticket.refresh_from_db()
        self.assertEqual(case.ticket.assignee_id,self.other.pk)
        with self.assertRaises(Rejected): close_ticket(self.other.pk,case.ticket_id)
        with self.assertRaises(Rejected): resolve(self.mod.pk,case.ticket_id,'upheld','Conflict')
        self.client.force_login(self.mod.user)
        self.assertNotContains(self.client.get('/support/'),'PRIVATE-APPEAL')
        self.client.force_login(self.other.user)
        response=self.client.get('/support/')
        self.assertContains(response,'PRIVATE-APPEAL')
        self.assertNotContains(response,'PRIVATE-ORIGINAL')
        resolve(self.other.pk,case.ticket_id,'review_needed','Synthetic recommendation')
        with self.assertRaises(Rejected): resolve(self.other.pk,case.ticket_id,'upheld','Replay')
        case.refresh_from_db()
        self.assertEqual(case.decision,'review_needed')
        source.refresh_from_db()
        self.assertEqual(source.status,'closed')
        self.assertEqual(AdminAction.objects.filter(action='appeal_reviewed').count(),1)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/support/'),'Рекомендован пересмотр')
    def test_dispute_appeal_excludes_both_parties_and_prior_resolver(self):
        # Both counterparty and prior resolver have routing privileges.
        counter=self.member('counter','central_admin')
        l=Listing.objects.create(owner=counter,expires_at=timezone.now()+timedelta(days=1))
        a=accept(apply(l.pk,self.a.pk).pk,counter.pk)
        dispute=open_dispute(self.a.pk,a.pk,1,'Synthetic dispute')
        route_tickets()
        dispute.ticket.refresh_from_db()
        prior=dispute.ticket.assignee_id
        resolve_dispute(prior,dispute.ticket_id,'cancel','Synthetic decision')
        case=submit(self.a.pk,dispute.ticket_id,'Synthetic appeal')
        route_tickets()
        case.ticket.refresh_from_db()
        self.assertIsNotNone(case.ticket.assignee_id)
        self.assertNotIn(case.ticket.assignee_id,{counter.pk,prior,self.a.pk})
        resolve(case.ticket.assignee_id,case.ticket_id,'review_needed','Synthetic')
        a.refresh_from_db()
        self.assertEqual(a.status,'cancelled')
    def test_bounded_escalation_no_reassignment_and_private_queue(self):
        now=timezone.now()
        tickets=[report(self.a.pk,'support',f'PRIVATE-{n}') for n in range(3)]
        route_tickets()
        SupportTicket.objects.filter(pk__in=[t.pk for t in tickets]).update(created_at=now-timedelta(hours=25))
        self.assertEqual(escalate_due(now,limit=1),1)
        self.assertEqual(escalate_due(now,limit=1),1)
        self.assertEqual(escalate_due(now,limit=1),1)
        self.assertEqual(escalate_due(now,limit=1),0)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get('/operations/escalations/').status_code,404)
        self.client.force_login(self.mod.user)
        response=self.client.get('/operations/escalations/')
        self.assertEqual(len(response.context['rows']),3)
        self.assertNotContains(response,'PRIVATE-')
        for t in tickets:
            t.refresh_from_db()
            self.assertIsNotNone(t.assignee_id)
            self.assertEqual(t.escalated_at,now)
