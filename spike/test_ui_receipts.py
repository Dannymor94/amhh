"""A2b: exact outcome receipts, not URL-controlled success or audit records."""
import time
from datetime import timedelta
from urllib.parse import urlencode
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase,override_settings
from django.urls import reverse
from django.utils import timezone
from .models import Member,Listing,MarketSubscription,FavoriteListing,SavedSearch,Profile,ResumeDraft
from .ui_receipts import KEY,MESSAGES

class FormClient(Client):
    """Use the same URL-encoded POST body as the native HTML forms."""
    def post(self,path,data=None,content_type='application/x-www-form-urlencoded',**extra):
        if content_type=='application/x-www-form-urlencoded':
            data=urlencode(data or {},doseq=True)
            # RequestFactory omits CONTENT_LENGTH for empty data, unlike a
            # framed HTTP POST. BodyLimit correctly requires an explicit length.
            # Do not mask deliberately malformed headers in negative tests.
            if not data:
                extra.setdefault('CONTENT_LENGTH','0')
                extra.setdefault('CONTENT_TYPE',content_type)
        return super().post(path,data=data,content_type=content_type,**extra)


# Match RC2's application middleware ordering: session persistence is outside
# the role transaction. No deployment/TLS claim is made by this HTTP test.
@override_settings(MIDDLEWARE=[settings.MIDDLEWARE[0],'spike.request_budget.BodyLimit',
    'spike.role_barrier.RoleBarrier',*settings.MIDDLEWARE[1:],'spike.request_budget.RequestBudget'])
class UIReceiptTests(TransactionTestCase):
    client_class=FormClient
    def setUp(self):
        U=get_user_model()
        self.a,self.b=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_receipt_'+n)) for n in ('a','b')]
        self.client.force_login(self.a.user)
        self.interests=reverse('interests')
        self.saved=reverse('saved_market')
        self.profile=reverse('profile_home')
        self.payload={'intent':'hire','skill':'Python','fmt':'unspecified'}

    def receipt(self,destination,code):
        return MESSAGES[destination][code]

    def test_interests_forgery_one_shot_and_destination_scope(self):
        saved=self.receipt('interests','saved')
        removed=self.receipt('interests','removed')
        for status in ('saved','removed'):
            r=self.client.get(self.interests,{'status':status})
            self.assertNotContains(r,saved)
            self.assertNotContains(r,removed)
        self.assertFalse(MarketSubscription.objects.exists())
        response=self.client.post(self.interests,self.payload)
        self.assertRedirects(response,self.interests+'?status=saved',fetch_redirect_response=False)
        self.assertEqual(MarketSubscription.objects.filter(member=self.a).count(),1)
        self.assertNotContains(self.client.get(self.saved),saved)
        self.assertIn('interests',self.client.session[KEY])
        r=self.client.get(response.url)
        self.assertContains(r,saved,count=1)
        self.assertContains(r,'role="status"')
        self.assertNotContains(self.client.get(response.url),saved)
        self.assertNotIn(KEY,self.client.session)
        watch=MarketSubscription.objects.get(member=self.a)
        response=self.client.post(reverse('delete_watch',args=[watch.pk]),{'section':'interests'})
        self.assertRedirects(response,self.interests+'?status=removed',fetch_redirect_response=False)
        self.assertFalse(MarketSubscription.objects.exists())
        self.assertContains(self.client.get(response.url),removed,count=1)
        self.assertNotContains(self.client.get(response.url),removed)

    def test_invalid_csrf_expired_and_other_account(self):
        saved=self.receipt('interests','saved')
        self.assertEqual(self.client.post(self.interests,self.payload|{'fmt':'course'}).status_code,200)
        self.assertFalse(MarketSubscription.objects.exists())
        self.assertNotContains(self.client.get(self.interests,{'status':'saved'}),saved)
        csrf=FormClient(enforce_csrf_checks=True)
        csrf.force_login(self.a.user)
        self.assertEqual(csrf.post(self.interests,self.payload).status_code,403)
        self.assertNotIn(KEY,csrf.session)
        self.assertEqual(self.client.post(self.interests,self.payload,content_type='multipart/form-data; boundary=BoUnDaRyStRiNg').status_code,415)
        self.assertNotIn(KEY,self.client.session)
        # Rejected transaction must not emit receipt or leave partial subscriptions.
        from .market_auto import subscribe
        for n in range(19): subscribe(self.a.pk,'hire',f'Synthetic topic {n}')
        r=self.client.post(self.interests,self.payload|{'intent':['hire','teach']})
        self.assertContains(r,'Не удалось включить уведомления')
        self.assertEqual(MarketSubscription.objects.filter(member=self.a).count(),19)
        self.assertNotIn(KEY,self.client.session)
        self.assertRedirects(self.client.post(self.interests,self.payload),self.interests+'?status=saved',fetch_redirect_response=False)
        self.assertIn('interests',self.client.session[KEY])
        other=FormClient();other.force_login(self.b.user)
        self.assertNotContains(other.get(self.interests,{'status':'saved'}),saved)
        self.assertEqual(other.post(reverse('delete_watch',args=[MarketSubscription.objects.filter(member=self.a).first().pk]),{'section':'interests'}).status_code,404)
        self.assertNotIn(KEY,other.session)
        self.assertRedirects(self.client.post(reverse('logout')),reverse('login'),fetch_redirect_response=False)
        self.assertNotIn(KEY,self.client.session)
        self.assertNotIn('_auth_user_id',self.client.session)
        self.client.force_login(self.b.user)
        self.assertNotContains(self.client.get(self.interests,{'status':'saved'}),saved)
        # Inject invalid server-side session fixtures; these are not client inputs.
        now=int(time.time())
        for row in ([self.a.pk,'saved',now+60],[self.b.pk,'saved',now-1],
                    [self.b.pk,'saved',now+999],[self.b.pk,'unknown',now+60],['bad']):
            session=self.client.session
            session[KEY]={'interests':row}
            session.save()
            self.assertNotContains(self.client.get(self.interests,{'status':'saved'}),saved)
            self.assertNotIn(KEY,self.client.session)

    def test_saved_market_receipts_and_actual_private_state(self):
        listing=Listing.objects.create(owner=self.b,kind='work',intent='hire',format='remote',
            title='Synthetic receipt listing',expires_at=timezone.now()+timedelta(days=2))
        path=reverse('favorite_listing',args=[listing.pk])
        for action,code in (('add','favorite_add'),('remove','favorite_remove')):
            self.assertRedirects(self.client.post(path,{'action':action}),self.saved,fetch_redirect_response=False)
            self.assertEqual(FavoriteListing.objects.filter(member=self.a,listing=listing).exists(),action=='add')
            message=self.receipt('saved_market',code)
            self.assertContains(self.client.get(self.saved),message,count=1)
            self.assertNotContains(self.client.get(self.saved),message)
        self.assertEqual(self.client.post(path,{'action':'unknown'}).status_code,404)
        self.assertNotIn(KEY,self.client.session)
        payload={'q':'Python','kind':'work','side':'offer','format':'remote'}
        self.assertRedirects(self.client.post(reverse('saved_search_add'),payload),self.saved,fetch_redirect_response=False)
        row=SavedSearch.objects.get(member=self.a)
        self.assertContains(self.client.get(self.saved),self.receipt('saved_market','search_save'),count=1)
        remove_url=reverse('saved_search_remove',args=[row.pk])
        # A genuinely unframed POST still fails closed, without touching state.
        self.assertEqual(self.client.generic('POST',remove_url,b'',content_type='application/x-www-form-urlencoded',CONTENT_LENGTH='').status_code,411)
        self.assertTrue(SavedSearch.objects.filter(pk=row.pk,member=self.a).exists())
        self.assertNotIn(KEY,self.client.session)
        self.assertRedirects(self.client.post(remove_url),self.saved,fetch_redirect_response=False)
        self.assertFalse(SavedSearch.objects.exists())
        self.assertContains(self.client.get(self.saved),self.receipt('saved_market','search_remove'),count=1)
        self.assertEqual(self.client.post(reverse('saved_search_remove',args=[row.pk])).status_code,404)
        self.assertNotIn(KEY,self.client.session)

    def test_resume_private_draft_and_private_profile_update(self):
        url=reverse('resume_builder')
        draft=self.receipt('profile_home','draft_saved')
        updated=self.receipt('profile_home','resume_updated')
        self.assertNotContains(self.client.get(self.profile,{'status':'published'}),updated)
        basic={'revision':0,'profile_revision':0,'action':'save','headline':'Synthetic resume','work_format':'remote'}
        self.assertRedirects(self.client.post(url,basic),self.profile,fetch_redirect_response=False)
        self.assertTrue(ResumeDraft.objects.filter(member=self.a).exists())
        self.assertFalse(Profile.objects.filter(member=self.a).exists())
        self.assertContains(self.client.get(self.profile),draft,count=1)
        self.assertNotContains(self.client.get(self.profile),draft)
        self.assertEqual(self.client.post(url+'?step=5',{'revision':0,'profile_revision':0,'action':'publish'}).status_code,409)
        self.assertNotIn(KEY,self.client.session)
        self.assertRedirects(self.client.post(url+'?step=5',{'revision':1,'profile_revision':0,'action':'publish'}),self.profile,fetch_redirect_response=False)
        self.assertFalse(ResumeDraft.objects.filter(member=self.a).exists())
        self.assertFalse(Profile.objects.get(member=self.a).discoverable)
        r=self.client.get(self.profile)
        self.assertContains(r,updated,count=1)
        self.assertContains(r,'Профиль скрыт от других участников')
        self.assertNotContains(self.client.get(self.profile),updated)
