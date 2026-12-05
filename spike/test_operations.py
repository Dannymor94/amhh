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
