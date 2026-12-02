from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Notification,Agreement
from .services import apply,accept
from .rules import rules,update_rules,BOUNDS
from .lifecycle import remind_due,transition

class IntegratedFlow(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_integrated_a'))
        self.b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_integrated_b'))
        self.admin=Member.objects.create(active=True,unit=1,role='central_admin')
    def test_reminder_and_rule_renewal(self):
        data={k:getattr(rules(),k) for k in BOUNDS}
        data.update(listing_days=14,reminder_days=3)
        update_rules(self.admin.pk,0,data)
        now=timezone.now()
        l=Listing.objects.create(owner=self.a,expires_at=now+timedelta(days=2))
        self.assertEqual(remind_due(now),1)
        self.assertEqual(remind_due(now),0)
        self.assertEqual(Notification.objects.filter(kind='listing_due').count(),1)
        renewed=transition(self.a.pk,l.pk,0,'renew')
        self.assertGreater(renewed.expires_at,now+timedelta(days=13))
        self.assertEqual(remind_due(now+timedelta(days=12)),1)
        self.assertEqual(Notification.objects.filter(kind='listing_due').count(),2)
    def test_browser_form_amendment_and_completion(self):
        l=Listing.objects.create(owner=self.a,description='Old terms',expires_at=timezone.now()+timedelta(days=5))
        a=accept(apply(l.pk,self.b.pk).pk,self.a.pk)
        url=f'/agreements/{a.pk}/action/'
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post(url,{'revision':1,'action':'propose','terms':'New terms'}).status_code,302)
        self.assertEqual(self.client.post(url,{'revision':2,'action':'approve'}).status_code,302)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.post(url,{'revision':2,'action':'approve'}).status_code,302)
        self.assertEqual(self.client.post(url,{'revision':1,'action':'confirm','evidence':'accepted'}).status_code,404)
        self.assertEqual(self.client.post(url,{'revision':2,'action':'confirm','evidence':'accepted'}).status_code,302)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.post(url,{'revision':2,'action':'confirm','evidence':'accepted'}).status_code,302)
        a.refresh_from_db()
        self.assertEqual((a.terms,a.status),('New terms','completed'))
        self.assertContains(self.client.get(f'/agreements/{a.pk}/thread/'),'Благодарность')
