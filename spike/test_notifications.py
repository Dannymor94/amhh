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


    def test_open_notice_is_owner_scoped_post_and_safe_redirect(self):
        from django.test import Client
        from .notifications import notice_destination,LABELS,notify
        for kind in LABELS:
            dest,label=notice_destination(kind,1)
            self.assertTrue(dest.startswith('/') and not dest.startswith('//'))
            self.assertTrue(label)
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        app=apply(l.pk,self.b.pk)
        n=Notification.objects.get(member=self.a,kind='application')
        url=f'/inbox/{n.pk}/open/'
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.post(url).status_code,404)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(url).status_code,405)
        c=Client(enforce_csrf_checks=True);c.force_login(self.a.user)
        c.get('/inbox/')
        self.assertEqual(c.post(url).status_code,403)
        response=c.post(url,{'next':'https://example.invalid/'},HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(response.status_code,302)
        self.assertEqual(response.url,f'/applications/{app.pk}/conversation/')
        n.refresh_from_db()
        self.assertIsNotNone(n.read_at)
        app.refresh_from_db()
        self.assertEqual(app.status,'pending')

    def test_chat_read_only_selected_incoming_notifications(self):
        from django.test import Client
        from .negotiation import send as early_send
        l=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        app=apply(l.pk,self.b.pk)
        one=early_send(self.a.pk,app.pk,uuid.uuid4(),'First')
        two=early_send(self.a.pk,app.pk,uuid.uuid4(),'Second')
        agreement=accept(app.pk,self.a.pk)
        late=send(agreement.pk,self.a.pk,uuid.uuid4(),'Third')
        url=f'/inbox/chat/{app.pk}/read/'
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.post(url,{'early':[one.pk]}).status_code,404)
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get(url).status_code,405)
        self.client.get(f'/agreements/{agreement.pk}/thread/')
        self.assertEqual(Notification.objects.filter(member=self.b,read_at__isnull=False).count(),0)
        c=Client(enforce_csrf_checks=True);c.force_login(self.b.user)
        c.get(f'/agreements/{agreement.pk}/thread/')
        self.assertEqual(c.post(url,{'early':[one.pk]}).status_code,403)
        data={'early':[one.pk],'later':[late.pk],'agreement':agreement.pk}
        response=c.post(url,data,HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value)
        self.assertEqual(response.json()['updated'],2)
        self.assertEqual(c.post(url,data,HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value).json()['updated'],0)
        self.assertIsNone(Notification.objects.get(member=self.b,key=f'application-message:{two.pk}').read_at)
        self.assertIsNone(Notification.objects.get(member=self.b,kind='accepted').read_at)
        self.assertEqual(self.client.post(url,{'agreement':agreement.pk+1,'later':[late.pk]}).status_code,404)
        self.assertEqual(self.client.post(url,{'early':[one.pk]*101}).status_code,404)
