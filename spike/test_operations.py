from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member, Listing, OutboxEvent
from .worker import run_tick

class OperationsTests(TransactionTestCase):
    def test_scoped_read_only_dashboard(self):
        User=get_user_model()
        admin_user=User.objects.create_user(username='synthetic_operator')
        normal_user=User.objects.create_user(username='synthetic_normal',is_superuser=True,is_staff=True)
        admin=Member.objects.create(active=True,unit=1,role='central_admin',user=admin_user)
        normal=Member.objects.create(active=True,unit=1,user=normal_user)
        Listing.objects.create(owner=normal,title='PRIVATE-SYNTHETIC-TITLE',expires_at=timezone.now()+timedelta(days=1))
        OutboxEvent.objects.create(key='PRIVATE-SYNTHETIC-KEY',kind='unsupported',status='failed')
        self.assertEqual(self.client.get('/operations/').status_code,404)
        self.client.force_login(normal_user)
        self.assertEqual(self.client.get('/operations/').status_code,404)
        self.client.force_login(admin_user)
        response=self.client.get('/operations/')
        self.assertContains(response,'Пульс платформы')
        self.assertContains(response,'Требуется внимание')
        self.assertNotContains(response,'PRIVATE-SYNTHETIC')
        self.assertEqual(response.context['active_listings'],1)
        self.assertEqual(response.context['automation']['failed'],1)
        self.assertIn('no-store',response['Cache-Control'])
        self.assertEqual(self.client.post('/operations/').status_code,405)
        admin.active=False
        admin.save()
        self.assertEqual(self.client.get('/operations/').status_code,404)

    def test_overdue_queue_visible_before_worker_and_expired_lease_explained(self):
        from .models import SupportTicket
        U=get_user_model()
        admin=Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_queue_admin'))
        normal=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_queue_author'))
        now=timezone.now()
        overdue=SupportTicket.objects.create(author=normal,category='support',body='PRIVATE-SYNTHETIC-OVERDUE')
        fresh=SupportTicket.objects.create(author=normal,category='support',body='PRIVATE-SYNTHETIC-FRESH')
        closed=SupportTicket.objects.create(author=normal,category='support',body='PRIVATE-SYNTHETIC-CLOSED',status='closed')
        SupportTicket.objects.filter(pk__in=[overdue.pk,closed.pk]).update(created_at=now-timedelta(hours=25))
        event=OutboxEvent.objects.create(key='PRIVATE-SYNTHETIC-LEASE',kind='agreement.completed',status='processing',lease_until=now-timedelta(minutes=1))
        self.client.force_login(normal.user)
        self.assertEqual(self.client.get('/operations/escalations/').status_code,404)
        self.client.force_login(admin.user)
        dashboard=self.client.get('/operations/')
        self.assertContains(dashboard,'Истёкшие захваты: 1.')
        self.assertContains(dashboard,'Просроченные обращения')
        self.assertEqual(dashboard.context['automation']['failed'],0)
        self.assertEqual(dashboard.context['automation']['support_overdue'],1)
        response=self.client.get('/operations/escalations/')
        self.assertEqual([r['id'] for r in response.context['rows']],[overdue.pk])
        self.assertContains(response,'Ожидает автоматической отметки')
        self.assertNotContains(response,'PRIVATE-SYNTHETIC')
        overdue.refresh_from_db()
        event.refresh_from_db()
        self.assertIsNone(overdue.escalated_at)
        self.assertEqual(event.status,'processing')
        self.assertEqual(self.client.get('/operations/failures/').context['rows'],[])
