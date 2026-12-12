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

    def test_long_outage_match_budget_across_watches_and_eventual_delivery(self):
        from unittest.mock import patch
        from .models import Skill
        from .market_auto import MATCH_MEMBER_LIMIT
        # Many currently eligible distinct offers after an extended scheduler outage.
        start=timezone.now()
        watches=[subscribe(self.a.pk,'hire','python'),subscribe(self.a.pk,'hire','sql'),subscribe(self.c.pk,'hire','python')]
        python=Skill.objects.get(name='python')
        sql=Skill.objects.get(name='sql')
        for n in range(35):
            item=Listing.objects.create(owner=self.b,kind='work',intent='hire',title=f'Synthetic {n}',capacity=1,expires_at=start+timedelta(days=120))
            item.skills.add(python,sql)
        now=start+timedelta(days=60)
        def advance(at):
            with patch('django.utils.timezone.now',return_value=at):
                for _ in range(4): scan_subscriptions(at)
        advance(now)
        def count(member): return Notification.objects.filter(member=member,kind='market_match').count()
        self.assertEqual(count(self.a),MATCH_MEMBER_LIMIT)
        self.assertEqual(count(self.c),MATCH_MEMBER_LIMIT)
        advance(now+timedelta(minutes=1))
        self.assertEqual(count(self.a),MATCH_MEMBER_LIMIT)
        self.assertEqual(count(self.c),MATCH_MEMBER_LIMIT)
        for minutes in (11,22,33,44): advance(now+timedelta(minutes=minutes))
        self.assertEqual(count(self.a),35)
        self.assertEqual(count(self.c),35)
        self.assertEqual(Notification.objects.filter(kind='market_match').count(),70)
        for member in (self.a,self.c):
            keys=Notification.objects.filter(member=member,kind='market_match').values_list('object_id',flat=True)
            self.assertEqual(len(set(keys)),35)


    def test_interests_http_contract(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.urls import reverse
        U=get_user_model()
        for member,name in ((self.a,'synthetic_interest_a'),(self.b,'synthetic_interest_b')):
            member.user=U.objects.create_user(username=name)
            member.save(update_fields=['user'])
        self.client.force_login(self.a.user)
        url=reverse('interests')
        response=self.client.get(url,{'kind':'work','side':'offer','q':'Python','format':'remote','region':'Ignored'})
        self.assertContains(response,'Бесплатные уведомления только внутри AM HH')
        self.assertEqual(response.context['form'].initial,{'skill':'Python','intent':['hire'],'fmt':'remote'})
        self.assertFalse(MarketSubscription.objects.exists())
        self.assertNotContains(response,'Ignored')
        self.assertNotIn('intent',self.client.get(url,{'kind':'work'}).context['form'].initial)
        bad=self.client.post(url,{'intent':'hire','skill':'Python','fmt':'course'})
        self.assertContains(bad,'Формат не соответствует направлению')
        self.assertFalse(MarketSubscription.objects.exists())
        data={'intent':'hire','skill':'Python','fmt':'remote'}
        csrf=Client(enforce_csrf_checks=True)
        csrf.force_login(self.a.user)
        self.assertEqual(csrf.post(url,data).status_code,403)
        self.assertRedirects(self.client.post(url,data),url+'?status=saved')
        self.assertRedirects(self.client.post(url,data),url+'?status=saved')
        watch=MarketSubscription.objects.get(member=self.a)
        self.assertContains(self.client.get(url),'Новые вакансии · python')
        self.assertContains(self.client.get(url),'Формат: Удалённо')
        match=self.listing(self.b,format='remote')
        self.listing(self.b,format='onsite',region='Synthetic city')
        self.listing(self.b,format='remote',skills=['sql'])
        self.listing(self.b,'teach','learning',format='course')
        self.assertEqual(run_tick()['market_matches'],1)
        notice=Notification.objects.get(member=self.a,kind='market_match')
        self.assertEqual(notice.object_id,match.pk)
        self.assertRedirects(self.client.post(reverse('notification_open',args=[notice.pk])),reverse('listing_detail',args=[match.pk]))
        self.client.force_login(self.b.user)
        self.assertNotContains(self.client.get(url),'Новые вакансии · python')
        self.assertEqual(self.client.post(reverse('delete_watch',args=[watch.pk])).status_code,404)
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(reverse('delete_watch',args=[watch.pk])).status_code,405)
        self.assertRedirects(self.client.post(reverse('delete_watch',args=[watch.pk]),{'section':'interests'}),url+'?status=removed')
        self.assertFalse(MarketSubscription.objects.exists())
        self.listing(self.b,format='remote')
        self.assertEqual(scan_subscriptions(timezone.now()+timedelta(minutes=30)),0)
        self.assertEqual(Notification.objects.filter(member=self.a,kind='market_match').count(),1)


    def test_interests_multi_choice_atomic_limit(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        self.a.user=get_user_model().objects.create_user(username='synthetic_multi_interest')
        self.a.save(update_fields=['user'])
        self.client.force_login(self.a.user)
        url=reverse('interests')
        bad=self.client.post(url,{'intent':['hire','teach'],'skill':'Python','fmt':'remote'})
        self.assertContains(bad,'Формат не соответствует направлению')
        self.assertFalse(MarketSubscription.objects.exists())
        bad=self.client.post(url,{'intent':['hire','invalid'],'skill':'Python','fmt':'unspecified'})
        self.assertEqual(bad.status_code,200)
        self.assertFalse(MarketSubscription.objects.exists())
        bad=self.client.post(url,{'skill':'Python','fmt':'unspecified'})
        self.assertEqual(bad.status_code,200)
        self.assertFalse(MarketSubscription.objects.exists())
        data={'intent':['hire','teach','hire'],'skill':'Python','fmt':'unspecified'}
        self.assertRedirects(self.client.post(url,data),url+'?status=saved')
        self.assertRedirects(self.client.post(url,data),url+'?status=saved')
        self.assertEqual(set(MarketSubscription.objects.values_list('intent',flat=True)),{'hire','teach'})
        self.assertEqual(MarketSubscription.objects.count(),2)
        for n in range(17):
            subscribe(self.a.pk,'hire',f'Synthetic topic {n}')
        self.assertEqual(MarketSubscription.objects.count(),19)
        rejected=self.client.post(url,{'intent':['hire','seek_job'],'skill':'New unique topic','fmt':'unspecified'})
        self.assertContains(rejected,'Не удалось включить уведомления')
        self.assertEqual(MarketSubscription.objects.count(),19)
        self.assertFalse(MarketSubscription.objects.filter(skill__name='new unique topic').exists())
        self.assertRedirects(self.client.post(url,{'intent':['hire','seek_job'],'skill':'Python','fmt':'unspecified'}),url+'?status=saved')
        self.assertEqual(MarketSubscription.objects.count(),20)
        self.assertRedirects(self.client.post(url,data),url+'?status=saved')
        self.assertEqual(MarketSubscription.objects.count(),20)
