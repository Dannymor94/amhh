from datetime import timedelta
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Notification,MarketSubscription,RecurringNeed,Profile
from .account import publish,save_profile
from .market_auto import subscribe,unsubscribe,personal_feed,scan_subscriptions,set_repeat,remind_repeats
from .services import Rejected,apply,accept
from .worker import run_tick

class MarketAutoTests(TransactionTestCase):
    def setUp(self):
        self.a=Member.objects.create(active=True,unit=1)
        self.b=Member.objects.create(active=True,unit=2)
        self.c=Member.objects.create(active=True,unit=3)
    def listing(self,owner,intent='hire',kind='work',**extra):
        return publish(owner.pk,{'kind':kind,'intent':intent,'title':'Synthetic opportunity','description':'Conditions','capacity':1,'skills':['python']}|extra)
    def test_watch_dedup_and_scoped_disable(self):
        a,b=self.a,self.b
        watch=subscribe(a.pk,'hire',' Python ')
        self.assertEqual(subscribe(a.pk,'hire','PYTHON').pk,watch.pk)
        own=self.listing(a)
        offered=self.listing(b)
        other=self.listing(b,'teach','learning')
        now=timezone.now()
        self.assertEqual([x['id'] for x in personal_feed(a.pk)['matches']],[offered.pk])
        self.assertEqual(scan_subscriptions(now),1)
        self.assertEqual(scan_subscriptions(now+timedelta(minutes=11)),0)
        self.assertEqual(Notification.objects.filter(kind='market_match').count(),1)
        with self.assertRaises(Rejected): unsubscribe(b.pk,watch.pk)
        unsubscribe(a.pk,watch.pk)
        self.listing(b)
        self.assertEqual(scan_subscriptions(now+timedelta(minutes=30)),0)
        self.assertEqual(personal_feed(a.pk)['watches'],[])
    def test_private_profile_recommendation_is_opt_in(self):
        row=self.listing(self.b)
        data={'headline':'Private synthetic','summary':'','discoverable':False,'skills':['python']}
        save_profile(self.a.pk,data|{'revision':0})
        self.assertEqual(personal_feed(self.a.pk)['matches'],[])
        save_profile(self.a.pk,data|{'revision':1,'recommendations_opt_in':True})
        self.assertEqual([x['id'] for x in personal_feed(self.a.pk)['matches']],[row.pk])
        self.assertEqual(personal_feed(self.c.pk)['matches'],[])
    def test_repeat_catches_up_once_and_never_publishes(self):
        row=self.listing(self.a,'seek_job')
        item=set_repeat(self.a.pk,row.pk,0,7)
        with self.assertRaises(Rejected): set_repeat(self.b.pk,row.pk,item.revision,7)
        with self.assertRaises(Rejected): set_repeat(self.a.pk,row.pk,0,30)
        later=timezone.now()+timedelta(days=70)
        self.assertEqual(remind_repeats(later),1)
        self.assertEqual(remind_repeats(later),0)
        self.assertEqual(Listing.objects.count(),1)
        self.assertEqual(Notification.objects.filter(kind='market_repeat').count(),1)
        item.refresh_from_db()
        self.assertEqual(item.next_due,later+timedelta(days=7))
        set_repeat(self.a.pk,row.pk,item.revision,0)
        self.assertEqual(remind_repeats(later+timedelta(days=100)),0)
    def test_worker_respects_full_inactive_and_expired(self):
        subscribe(self.a.pk,'hire','python')
        full=self.listing(self.b)
        accept(apply(full.pk,self.c.pk).pk,self.b.pk)
        inactive=self.listing(self.c)
        self.c.active=False;self.c.save(update_fields=['active'])
        expired=self.listing(self.b)
        expired.expires_at=timezone.now()-timedelta(seconds=1);expired.save(update_fields=['expires_at'])
        ok=self.listing(self.b)
        tick=run_tick()
        self.assertEqual(tick['market_matches'],1)
        self.assertEqual(Notification.objects.get(kind='market_match').object_id,ok.pk)
