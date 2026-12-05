from datetime import timedelta
import uuid
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Notification
from .services import apply,accept,confirm
from .conversations import send
from .notifications import inbox

class NotificationTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_notify_a'))
        self.b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_notify_b'))
        self.c=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_notify_c'))
    def test_scoped_transactional_inbox(self):
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        app=apply(l.pk,self.b.pk)
        apply(l.pk,self.b.pk)
        agreement=accept(app.pk,self.a.pk)
        accept(app.pk,self.a.pk)
        nonce=uuid.uuid4()
        send(agreement.pk,self.a.pk,nonce,'PRIVATE-SYNTHETIC')
        send(agreement.pk,self.a.pk,nonce,'PRIVATE-SYNTHETIC')
        confirm(agreement.pk,self.a.pk,1)
        confirm(agreement.pk,self.b.pk,1)
        confirm(agreement.pk,self.b.pk,1)
        self.assertEqual(Notification.objects.count(),5)
        self.assertEqual(inbox(self.c.pk),[])
        n=Notification.objects.filter(member=self.b,kind='message').get()
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.post(f'/inbox/{n.pk}/read/').status_code,404)
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get('/inbox/'),'Новое сообщение')
        self.assertNotContains(self.client.get('/inbox/'),'PRIVATE-SYNTHETIC')
        self.assertEqual(self.client.post(f'/inbox/{n.pk}/read/').status_code,302)
        n.refresh_from_db()
        self.assertIsNotNone(n.read_at)

    def test_mark_all_read_is_scoped_and_post_only(self):
        from .notifications import notify
        a=notify(self.a.pk,'listing_due',1,'synthetic-a')
        b=notify(self.b.pk,'listing_due',2,'synthetic-b')
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get('/inbox/read-all/').status_code,405)
        self.assertContains(self.client.get('/inbox/'),'Непрочитанных: 1')
        self.assertEqual(self.client.post('/inbox/read-all/').status_code,302)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertIsNotNone(a.read_at)
        self.assertIsNone(b.read_at)
        self.assertContains(self.client.get('/inbox/'),'Непрочитанных: 0')
        self.a.active=False; self.a.save(update_fields=['active'])
        self.assertEqual(self.client.post('/inbox/read-all/').status_code,404)
