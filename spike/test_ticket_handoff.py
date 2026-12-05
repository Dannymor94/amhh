from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,SupportTicket,AdminAction,AutomationRules
from .ticket_handoff import transfer,options
from .services import Rejected

class TicketHandoffTests(TransactionTestCase):
    def person(self,name,role='central_admin'):
        return Member.objects.create(active=True,unit=1,role=role,support_until=timezone.now()+timedelta(hours=1),user=get_user_model().objects.create_user(username='synthetic_transfer_'+name))
    def setUp(self):
        self.a=self.person('a');self.b=self.person('b');self.c=self.person('c')
        self.author=self.person('author','member')
        self.ticket=SupportTicket.objects.create(author=self.author,assignee=self.a,conflict_member=self.c,category='support',body='PRIVATE TICKET')
    def test_scoped_transfer_and_stale_replay(self):
        self.assertNotIn(self.c.pk,options(self.a.pk,self.ticket.pk)['available'])
        with self.assertRaises(Rejected): transfer(self.a.pk,self.ticket.pk,self.c.pk,0,'Conflict')
        with self.assertRaises(Rejected): transfer(self.b.pk,self.ticket.pk,self.a.pk,0,'Not assigned')
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(f'/support/{self.ticket.pk}/handoff/'),'Передача обращения')
        item=transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'Synthetic handoff')
        self.assertNotContains(self.client.get('/support/'),'PRIVATE TICKET')
        self.assertEqual(self.client.get(f'/support/{self.ticket.pk}/handoff/').status_code,404)
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get('/support/'),'PRIVATE TICKET')
        with self.assertRaises(Rejected): transfer(self.b.pk,self.ticket.pk,self.a.pk,0,'Stale')
        transfer(self.b.pk,self.ticket.pk,self.a.pk,item.pk,'Return')
        self.assertEqual(AdminAction.objects.filter(action='ticket_handoff').count(),2)
        with self.assertRaises(Rejected): transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'Replay')
    def test_capacity_availability_and_csrf(self):
        AutomationRules.objects.create(pk=1,ticket_capacity=1)
        SupportTicket.objects.create(author=self.author,assignee=self.b,category='support',body='Occupied')
        with self.assertRaises(Rejected): transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'Full')
        SupportTicket.objects.filter(assignee=self.b).update(status='closed')
        self.b.support_until=None;self.b.save(update_fields=['support_until'])
        with self.assertRaises(Rejected): transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'Unavailable')
        client=Client(enforce_csrf_checks=True);client.force_login(self.a.user)
        self.assertEqual(client.post(f'/support/{self.ticket.pk}/handoff/',{'target':self.b.pk,'revision':0,'reason':'Synthetic'}).status_code,403)

    def test_planned_absence_keeps_ticket_until_independent_capacity(self):
        from .rules import availability
        from .community import route_tickets
        from .worker import health
        from .models import TicketHandoff,Notification
        availability(self.b.pk,False)
        availability(self.a.pk,False,release=True)
        self.assertEqual(route_tickets(),0)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id,self.a.pk)
        self.assertEqual(health(timezone.now())['unrouted'],1)
        availability(self.b.pk,True)
        self.assertEqual(route_tickets(limit=1),1)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id,self.b.pk)
        row=TicketHandoff.objects.get(ticket=self.ticket)
        self.assertTrue(row.automatic)
        self.assertEqual((row.source_id,row.target_id),(self.a.pk,self.b.pk))
        self.assertEqual(Notification.objects.filter(member=self.b,kind='ticket_assigned').count(),1)
        self.assertEqual(route_tickets(),0)
        self.assertEqual(health(timezone.now())['unrouted'],0)
        availability(self.a.pk,True)
        self.a.refresh_from_db()
        self.assertFalse(self.a.support_release)

    def test_no_new_work_mode_does_not_move_existing_ticket(self):
        from .rules import availability
        from .community import route_tickets
        availability(self.a.pk,False)
        self.assertEqual(route_tickets(),0)
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id,self.a.pk)

    def test_inactive_assignee_reroute_records_revision_without_false_consent(self):
        from .community import route_tickets
        from .models import TicketHandoff
        self.a.active=False;self.a.save(update_fields=['active'])
        self.assertEqual(route_tickets(),1)
        row=TicketHandoff.objects.get(ticket=self.ticket)
        self.assertTrue(row.automatic)
        self.assertEqual((row.source_id,row.target_id),(self.a.pk,self.b.pk))
        self.assertFalse(AdminAction.objects.filter(action='ticket_auto_handoff').exists())
        self.a.active=True;self.a.save(update_fields=['active'])
        self.b.active=False;self.b.save(update_fields=['active'])
        self.assertEqual(route_tickets(),1)
        self.b.active=True;self.b.save(update_fields=['active'])
        with self.assertRaises(Rejected): transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'Old form')


    def test_capped_head_does_not_starve_eligible_tail(self):
        from .community import route_tickets
        from .worker import health
        from .models import TicketHandoff
        from .rules import availability
        availability(self.a.pk,False,release=True)
        TicketHandoff.objects.bulk_create([TicketHandoff(ticket=self.ticket,source=self.a,target=self.b,reason='Synthetic historical transfer') for _ in range(100)])
        tail=SupportTicket.objects.create(author=self.author,category='support',body='Eligible tail')
        self.assertEqual(route_tickets(limit=1),1)
        self.ticket.refresh_from_db();tail.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id,self.a.pk)
        self.assertIsNotNone(tail.assignee_id)
        self.assertEqual(TicketHandoff.objects.filter(ticket=self.ticket).count(),100)
        self.assertEqual(health(timezone.now())['handoff_capped'],1)
        self.assertTrue(health(timezone.now())['attention'])
        self.assertTrue(options(self.a.pk,self.ticket.pk)['capped'])
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(f'/support/{self.ticket.pk}/handoff/'),'Лимит передач исчерпан')
        self.assertNotContains(self.client.get(f'/support/{self.ticket.pk}/handoff/'),'Новый ответственный')


    def test_http_retry_requires_current_assignment_and_available_capacity(self):
        url=f'/support/{self.ticket.pk}/handoff/'
        first=transfer(self.a.pk,self.ticket.pk,self.b.pk,0,'First')
        latest=transfer(self.b.pk,self.ticket.pk,self.a.pk,first.pk,'Return')
        self.client.force_login(self.a.user)
        response=self.client.post(url,{'target':self.b.pk,'revision':0,'reason':'Old'})
        self.assertContains(response,'Передача не выполнена',status_code=409)
        self.assertIn('no-store',response['Cache-Control'])
        self.ticket.refresh_from_db()
        self.assertEqual(self.ticket.assignee_id,self.a.pk)
        AutomationRules.objects.create(pk=1,ticket_capacity=1)
        SupportTicket.objects.create(author=self.author,assignee=self.b,category='support',body='Occupied')
        self.assertNotIn(self.b.pk,options(self.a.pk,self.ticket.pk)['available'])
        response=self.client.post(url,{'target':self.b.pk,'revision':latest.pk,'reason':'Full'})
        self.assertContains(response,'Передача не выполнена',status_code=409)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.post(url,{'target':self.a.pk,'revision':0,'reason':'Foreign'}).status_code,404)
