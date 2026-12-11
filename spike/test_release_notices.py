from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Member,Notification
from .notifications import notify
from .account import publish
from .services import apply

class ReleaseNoticesTests(TransactionTestCase):
    def test_scoped_unread_and_direct_reply(self):
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_notice_'+n))
        a,b=member('a'),member('b')
        listing=publish(a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        app=apply(listing.pk,b.pk)
        notify(b.pk,'application_message',app.pk,'synthetic-other')
        self.client.force_login(a.user)
        response=self.client.get('/inbox/')
        self.assertContains(response,'Уведомления: есть непрочитанные')
        notice=Notification.objects.get(member=a,kind='application')
        self.assertContains(response,f'/inbox/{notice.pk}/open/')
        self.assertEqual(self.client.post(f'/inbox/{notice.pk}/open/').url,f'/applications/{app.pk}/conversation/')
        self.assertFalse(Notification.objects.filter(pk=notice.pk,read_at__isnull=True).exists())
        notify(a.pk,'application_message',app.pk,'synthetic-extra')
        self.assertEqual(self.client.get('/inbox/read-all/').status_code,405)
        c=Client(enforce_csrf_checks=True);c.force_login(a.user)
        self.assertEqual(c.post('/inbox/read-all/').status_code,403)
        self.assertEqual(self.client.post('/inbox/read-all/').status_code,302)
        self.assertFalse(Notification.objects.filter(member=a,read_at__isnull=True).exists())
        self.assertTrue(Notification.objects.filter(member=b,read_at__isnull=True).exists())
        self.assertNotContains(self.client.get('/inbox/'),'Уведомления: есть непрочитанные')
