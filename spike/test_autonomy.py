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
