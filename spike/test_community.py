from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,InitiativeVote,GroupInterest,Gratitude,SupportTicket
from . import community as c
from .services import apply,accept,confirm,Rejected
from .worker import run_tick

class CommunityTests(TransactionTestCase):
    def member(self,n,role='member'):
        return Member.objects.create(active=True,unit=1,role=role,user=get_user_model().objects.create_user(username=f'synthetic_{n}'))
    def setUp(self):
        self.a=self.member('a')
        self.b=self.member('b')
        self.admin=self.member('admin','central_admin')
    def test_vote_and_human_publication(self):
        item=c.propose(self.a.pk,'Idea','Synthetic terms')
        c.vote(self.b.pk,item.pk)
        c.vote(self.b.pk,item.pk)
        self.assertEqual(InitiativeVote.objects.count(),1)
        self.assertEqual(Listing.objects.count(),0)
        with self.assertRaises(Rejected): c.publish_task(self.b.pk,item.pk)
        l=c.publish_task(self.admin.pk,item.pk)
        self.assertEqual(c.publish_task(self.admin.pk,item.pk).pk,l.pk)
        self.assertEqual((Listing.objects.count(),l.kind),(1,'freelance'))
    def test_group_requires_active_interest_and_organizer(self):
        group=c.create_group(self.a.pk,'Study','Synthetic')
        members=[self.member(str(i)) for i in range(5)]
        for m in members: c.interest(m.pk,group.pk)
        c.interest(members[0].pk,group.pk)
        self.assertEqual(GroupInterest.objects.count(),5)
        members[0].active=False
        members[0].save()
        with self.assertRaises(Rejected): c.start_group(self.a.pk,group.pk)
        c.interest(self.b.pk,group.pk)
        with self.assertRaises(Rejected): c.start_group(self.admin.pk,group.pk)
        self.assertEqual(c.start_group(self.a.pk,group.pk).status,'started')
    def test_optional_gratitude(self):
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        a=accept(apply(l.pk,self.b.pk).pk,self.a.pk)
        with self.assertRaises(Rejected): c.thank(self.a.pk,a.pk)
        confirm(a.pk,self.a.pk,1)
        confirm(a.pk,self.b.pk,1)
        c.thank(self.a.pk,a.pk)
        c.thank(self.a.pk,a.pk)
        with self.assertRaises(Rejected): c.thank(self.admin.pk,a.pk)
        self.assertEqual(Gratitude.objects.count(),1)
    def test_support_routing_and_scope(self):
        other=self.member('admin2','central_admin')
        first=c.report(self.a.pk,'complaint','PRIVATE-SYNTHETIC')
        second=c.report(self.b.pk,'technical','Synthetic issue')
        run_tick()
        first.refresh_from_db();second.refresh_from_db()
        self.assertNotEqual(first.assignee_id,second.assignee_id)
        self.assertEqual(c.tickets_for(self.b.pk)[0]['id'],second.pk)
        with self.assertRaises(Rejected): c.close_ticket(other.pk if first.assignee_id==self.admin.pk else self.admin.pk,first.pk)
        c.close_ticket(first.assignee_id,first.pk)
        first.refresh_from_db()
        self.assertEqual(first.status,'closed')
        # Revoked assignees are re-routed, not exposed to all admins.
        Member.objects.filter(pk=second.assignee_id).update(active=False)
        c.route_tickets()
        second.refresh_from_db()
        self.assertNotEqual(second.assignee_id,other.pk if first.assignee_id==self.admin.pk else self.admin.pk)
    def test_http_scope_and_csrf(self):
        from django.test import Client
        self.assertEqual(self.client.get('/community/').status_code,404)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post('/community/new/initiative/',{'title':'Idea','description':'Synthetic'}).status_code,302)
        self.assertContains(self.client.get('/community/'),'Idea')
        item=c.report(self.b.pk,'support','PRIVATE-SYNTHETIC')
        self.assertNotContains(self.client.get('/support/'),'PRIVATE-SYNTHETIC')
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.a.user)
        self.assertEqual(csrf.post('/support/',{'category':'support','body':'Synthetic'}).status_code,403)

    def test_unassigned_when_no_eligible_admin(self):
        from .worker import health
        t=c.report(self.admin.pk,'complaint','Synthetic own report')
        self.assertEqual(c.route_tickets(),0)
        t.refresh_from_db()
        self.assertIsNone(t.assignee_id)
        self.assertEqual(health(timezone.now())['unrouted'],1)
        self.assertTrue(health(timezone.now())['attention'])
        other=self.member('next','central_admin')
        self.assertEqual(c.route_tickets(),1)
        t.refresh_from_db()
        self.assertEqual(t.assignee_id,other.pk)
        self.assertEqual(c.route_tickets(),0)
