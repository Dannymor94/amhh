from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,MarketWeek
from .metrics import refresh,clear_history
from .services import apply,accept,confirm

class MetricsTests(TransactionTestCase):
    def test_weekly_bands_no_backfill_and_admin_scope(self):
        U=get_user_model()
        admin=Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_metrics_admin'))
        members=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_metrics_'+str(i))) for i in range(6)]
        now=timezone.now()
        for person in members[:5]:
            Listing.objects.create(owner=person,kind='work',intent='seek_job',title='SECRET METRIC TITLE',expires_at=now+timedelta(days=90))
        for _ in range(6):
            Listing.objects.create(owner=members[5],kind='freelance',intent='seek_service',expires_at=now+timedelta(days=90))
        self.assertTrue(refresh(now))
        self.assertFalse(refresh(now+timedelta(seconds=1)))
        row=MarketWeek.objects.get()
        self.assertEqual(row.rows[0]['free_demand'],'5–9')
        self.assertEqual(row.rows[0]['no_reply'],'5–9')
        self.assertIsNone(row.rows[1]['free_demand'])
        self.assertNotIn('SECRET METRIC TITLE',str(row.rows))
        self.assertTrue(refresh(now+timedelta(weeks=3)))
        self.assertEqual(MarketWeek.objects.count(),2)
        self.client.force_login(members[0].user)
        self.assertEqual(self.client.get('/operations/metrics/').status_code,404)
        self.client.force_login(admin.user)
        self.assertContains(self.client.get('/operations/metrics/'),'5–9')
        clear_history(now+timedelta(weeks=3))
        self.assertEqual(MarketWeek.objects.count(),1)
        self.assertTrue(MarketWeek.objects.get().suppressed)
        self.assertFalse(refresh(now+timedelta(weeks=3)))
        self.assertTrue(refresh(now+timedelta(weeks=4)))
