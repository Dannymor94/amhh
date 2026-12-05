"""Accelerated state-clock simulation; not 90 days of actual uptime."""
from datetime import timedelta
from unittest.mock import patch
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Agreement,OutboxEvent,EventReceipt,Notification,SupportTicket
from .services import apply,accept,confirm
from .community import report,close_ticket
from .rules import availability
from .outbox import claim,process_db_event
from .worker import run_tick,health

class AutonomySimulation(TransactionTestCase):
    def test_ninety_virtual_days_with_outages_and_operator_rotation(self):
        base=timezone.now()
        founder=Member.objects.create(active=False,unit=1,role='central_admin')
        operators=[Member.objects.create(active=True,unit=1,role='central_admin') for _ in range(2)]
        a=Member.objects.create(active=True,unit=2)
        b=Member.objects.create(active=True,unit=3)
        stable=Listing.objects.create(owner=a,expires_at=base+timedelta(days=2))
        ongoing=accept(apply(stable.pk,b.pk).pk,a.pk)
        skipped=set(range(12,19))|set(range(41,49))|set(range(70,80))
        outcomes=0
        created=0
        ticks=0
        for day in range(90):
            now=base+timedelta(days=day)
            with patch('django.utils.timezone.now',return_value=now):
                if day%3==0:
                    listing=Listing.objects.create(owner=a,title=f'Synthetic {day}',expires_at=now+timedelta(days=10),capacity=2)
                    created+=1
                    item=accept(apply(listing.pk,b.pk).pk,a.pk)
                    confirm(item.pk,a.pk,1)
                    confirm(item.pk,b.pk,1)
                    outcomes+=1
                    # Repeated result confirmation must not generate a second event.
                    confirm(item.pk,b.pk,1)
                if day%5==0:
                    report(b.pk,'technical',f'Synthetic day {day}')
                if day in skipped:
                    if day==12: claim(now,seconds=1)
                    continue
                op=operators[day%2]
                availability(op.pk,True)
                if day==30:
                    # An earlier owner's lost lease is fenced even during catch-up.
                    event=OutboxEvent.objects.create(key='simulation-crash',kind='agreement.completed')
                    pk,token=claim(now,seconds=1)
                    later=now+timedelta(seconds=2)
                    self.assertFalse(process_db_event(pk,token,clock=lambda:later))
                    run_tick(clock=lambda:later,limit=5)
                    outcomes+=1
                run_tick(clock=lambda:now,limit=5)
                ticks+=1
                # Ordinary delegated operators, not the founder, handle human decisions.
                for ticket in SupportTicket.objects.filter(status='open',assignee__isnull=False):
                    close_ticket(ticket.assignee_id,ticket.pk)
                # Repeated same-clock scheduler invocation must be safe.
                run_tick(clock=lambda:now,limit=5)
        end=base+timedelta(days=90)
        with patch('django.utils.timezone.now',return_value=end):
            availability(operators[0].pk,True)
            for _ in range(10): run_tick(clock=lambda:end,limit=5)
            for ticket in SupportTicket.objects.filter(status='open',assignee__isnull=False):
                close_ticket(ticket.assignee_id,ticket.pk)
            self.assertFalse(health(end)['attention'])
        ongoing.refresh_from_db();stable.refresh_from_db()
        self.assertEqual((ongoing.status,stable.status),('active','archived'))
        self.assertEqual(OutboxEvent.objects.count(),outcomes)
        self.assertEqual(EventReceipt.objects.count(),outcomes)
        self.assertFalse(OutboxEvent.objects.exclude(status='done').exists())
        self.assertFalse(SupportTicket.objects.filter(status='open').exists())
        self.assertFalse(SupportTicket.objects.filter(assignee=founder).exists())
        self.assertEqual(Notification.objects.filter(kind='listing_due').count(),
                         Notification.objects.filter(kind='listing_due').values('key').distinct().count())
        self.assertEqual(Listing.objects.count(),created+1)
        print(f'AUTONOMY_SIM_PASS days=90 skipped_days={len(skipped)} normal_days={ticks} outcomes={outcomes} listings={created+1} tickets={SupportTicket.objects.count()}',flush=True)


    def test_extended_ninety_days_learning_budget_appeals_and_succession(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from .models import AutomationRules,GroupInterest,MarketWeek,TicketHandoff,AdminHandover,BudgetPlan
        from .learning import create,change
        from .budget import propose as budget_propose,decide as budget_decide,month_offset
        from .moderation import report as content_report,decide as moderate
        from .content_appeals import submit as appeal,resolve
        from .handover import propose as handover,decide as accept_handover
        password='Synthetic-Only!42River'
        def person(name,role='member',active=True):
            user=get_user_model().objects.create_user(username='synthetic_extended_'+name,password=password)
            return Member.objects.create(active=active,unit=1,role=role,user=user)
        founder=person('founder','central_admin',False)
        a=person('admin_a','central_admin');b=person('admin_b','central_admin')
        successor=person('successor')
        teacher=person('teacher');p=person('p');q=person('q')
        AutomationRules.objects.create(pk=1,group_min=2)
        base=timezone.now().replace(hour=12,minute=0,second=0,microsecond=0)
        skipped=set(range(12,19))|set(range(41,49))|set(range(70,80))
        def act(member,group,action,participant=None):
            group.refresh_from_db()
            return change(member.pk,group.pk,group.revision,action,participant)
        def new_group(now,start,end):
            group=create(teacher.pk,'Synthetic course','Program',2,timezone.localdate(now)+timedelta(days=start),timezone.localdate(now)+timedelta(days=end),'18:00 UTC')
            act(p,group,'join');act(q,group,'join')
            return group
        def tick(now):
            return run_tick(clock=lambda:now,limit=5)
        for day in range(90):
            now=base+timedelta(days=day)
            with patch('django.utils.timezone.now',return_value=now):
                if day==0:
                    g=new_group(now,3,4)
                    missed=new_group(now,13,14)
                    self.assertTrue(self.client.login(username=founder.user.username,password=password))
                    self.assertEqual(self.client.get('/operations/').status_code,404)
                if day==3: act(teacher,g,'start')
                if day==4:
                    act(teacher,g,'finish')
                    for member in (p,q):
                        act(teacher,g,'offer_attendance',member.pk)
                        act(member,g,'confirm_attendance')
                if day==5:
                    availability(a.pk,True);availability(b.pk,False)
                    ticket=report(p.pk,'technical','Synthetic handoff')
                    tick(now);ticket.refresh_from_db()
                    self.assertEqual(ticket.assignee_id,a.pk)
                if day==6:
                    availability(a.pk,False,release=True)
                    tick(now);ticket.refresh_from_db()
                    self.assertEqual(ticket.assignee_id,a.pk)
                    self.assertGreater(health(now)['unrouted'],0)
                if day==7:
                    availability(b.pk,True)
                    tick(now);ticket.refresh_from_db()
                    self.assertEqual(ticket.assignee_id,b.pk)
                    close_ticket(b.pk,ticket.pk)
                if day==8:
                    availability(b.pk,True)
                    listing=Listing.objects.create(owner=teacher,title='Synthetic moderation',expires_at=now+timedelta(days=20))
                    complaint=content_report(p.pk,'listing',listing.pk,'Synthetic report')
                    tick(now);complaint.ticket.refresh_from_db()
                    self.assertEqual(complaint.ticket.assignee_id,b.pk)
                    moderate(b.pk,complaint.pk,'hide',listing.revision,'Synthetic decision')
                if day==9:
                    availability(a.pk,True);availability(b.pk,False)
                    case=appeal(teacher.pk,complaint.pk,'Synthetic independent appeal')
                    tick(now);case.ticket.refresh_from_db()
                    self.assertEqual(case.ticket.assignee_id,a.pk)
                    listing.refresh_from_db()
                    resolve(a.pk,case.pk,'restored',listing.revision,'Synthetic independent decision')
                if day==10:
                    period=month_offset(timezone.localdate(now).replace(day=1),1)
                    plan=budget_propose(a.pk,period,0,{'infrastructure':100,'support':0,'development':0,'other':0,'expected_donations':100})
                    budget_decide(b.pk,plan.pk,'approve','Synthetic independent approval')
                if day==20:
                    offer=handover(a.pk,successor.pk,password)
                    before=Client()
                    self.assertTrue(before.login(username=successor.user.username,password=password))
                    self.assertEqual(before.get('/operations/').status_code,404)
                    self.assertEqual(accept_handover(successor.pk,offer.pk,'accept',password).status,'accepted')
                    self.assertEqual(before.get('/operations/').status_code,404)
                    self.assertTrue(self.client.login(username=successor.user.username,password=password))
                    self.assertEqual(self.client.get('/operations/').status_code,200)
                    self.assertTrue(self.client.login(username=a.user.username,password=password))
                    self.assertEqual(self.client.get('/operations/').status_code,404)
                if day==30:
                    interrupted=new_group(now,0,1)
                    act(teacher,interrupted,'start')
                if day not in skipped:
                    tick(now)
                self.assertEqual(Member.objects.filter(active=True,role='central_admin').count(),2)
        end=base+timedelta(days=90)
        with patch('django.utils.timezone.now',return_value=end):
            tick(end)
            self.assertFalse(health(end)['attention'])
        g.refresh_from_db();missed.refresh_from_db();interrupted.refresh_from_db()
        self.assertEqual((g.status,missed.status,interrupted.status),('completed','cancelled','interrupted'))
        self.assertEqual(GroupInterest.objects.filter(state='completed').count(),2)
        self.assertEqual(TicketHandoff.objects.filter(ticket=ticket,automatic=True).count(),1)
        self.assertEqual(AdminHandover.objects.filter(status='accepted').count(),1)
        self.assertEqual(BudgetPlan.objects.filter(status='approved').count(),1)
        self.assertFalse(SupportTicket.objects.filter(status='open').exists())
        self.assertFalse(SupportTicket.objects.filter(assignee=founder).exists())
        self.assertEqual(Notification.objects.filter(kind='group_auto_closed').count(),6)
        self.assertLessEqual(MarketWeek.objects.count(),26)
        print('EXTENDED_AUTONOMY_PASS days=90 skipped_days=25 learning=3 attendance=2 planned_handoff=1 appeal=1 budget=1 succession=1 login_scope=1',flush=True)
