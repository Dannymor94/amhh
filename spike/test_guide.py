from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Profile,Listing,Notification,RecoveryCode,MarketSubscription
from .services import apply,Rejected
from .guide import guide

class GuideTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.pending=[Member.objects.create(active=i<2,unit=1,user=U.objects.create_user(username='synthetic_guide_'+str(i))) for i in range(3)]
    def test_newcomer_has_optional_steps_and_six_intents(self):
        self.assertTrue(guide(self.a.pk)['newcomer'])
        self.client.force_login(self.a.user)
        response=self.client.get('/guide/')
        self.assertContains(response,'Нет обязательной последовательности')
        for intent in ('seek_job','hire','seek_service','offer_service','seek_learning','teach'):
            self.assertContains(response,'?intent='+intent)
            self.assertEqual(self.client.get('/listings/new/?intent='+intent).context['form'].initial['intent'],intent)
        self.assertEqual(self.client.get('/listings/new/').context['form'].initial['intent'],'hire')
        self.assertFalse(Profile.objects.exists())
        self.assertFalse(Listing.objects.exists())
        self.assertFalse(MarketSubscription.objects.exists())
        self.assertFalse(RecoveryCode.objects.exists())
        self.client.force_login(self.pending.user)
        self.assertEqual(self.client.get('/guide/').status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get('/guide/').status_code,404)
    def test_actions_are_scoped_and_update_from_real_state(self):
        row=Listing.objects.create(owner=self.a,title='PRIVATE TITLE',expires_at=timezone.now()+timedelta(days=2))
        apply(row.pk,self.b.pk,'PRIVATE REPLY')
        Profile.objects.create(member=self.a,headline='Specialist',discoverable=False)
        RecoveryCode.objects.create(member=self.a,digest='f'*64)
        Notification.objects.create(member=self.a,key='guide-test',kind='application',object_id=row.pk)
        a=guide(self.a.pk);b=guide(self.b.pk)
        self.assertTrue(a['has_profile'])
        self.assertTrue(a['has_recovery'])
        self.assertTrue(a['has_publication'])
        self.assertFalse(b['has_recovery'])
        self.assertEqual(a['actions'][0]['title'],'Проверить входящие отклики')
        self.assertFalse(any(x['title']=='Проверить входящие отклики' for x in b['actions']))
        self.assertNotIn('PRIVATE',str(a))
        self.assertNotIn('f'*64,str(a))
        self.client.force_login(self.b.user)
        self.assertNotContains(self.client.get('/for-you/'),'Проверить входящие отклики')
        response=self.client.get('/?pay_mode=range&pay_unit=unspecified')
        self.assertContains(response,'Проверьте параметры поиска',status_code=400)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/for-you/'),'Проверить входящие отклики')
        self.assertContains(self.client.get('/more/'),'Безопасность аккаунта')
        self.assertNotContains(self.client.get('/more/'),'Пульс платформы')

    def test_publication_choice_is_direct_read_only_and_role_scoped(self):
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/for-you/'),'href="/publish/"')
        response=self.client.get('/publish/')
        self.assertContains(response,'Создать объявление')
        self.assertNotContains(response,'Подготовка аккаунта')
        for intent in ('seek_job','hire','seek_service','offer_service','seek_learning','teach'):
            self.assertContains(response,'/listings/new/?intent='+intent,count=1)
            self.assertEqual(self.client.get('/listings/new/?intent='+intent).context['form'].initial['intent'],intent)
        self.assertFalse(Listing.objects.exists())
        self.assertFalse(Profile.objects.exists())
        self.assertEqual(self.client.post('/publish/').status_code,405)
        self.client.force_login(self.pending.user)
        self.assertEqual(self.client.get('/publish/').status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get('/publish/').status_code,404)
