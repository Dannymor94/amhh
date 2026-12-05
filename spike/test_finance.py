from django.contrib.auth import get_user_model
from django.test import Client,TransactionTestCase
from django.utils import timezone
from .models import Member,FinanceReport,AdminAction
from .finance import publish,decorate
from .services import Rejected

class FinanceTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,role='central_admin',user=U.objects.create_user(username='synthetic_fin_admin'))
        self.b=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_fin_member',is_staff=True,is_superuser=True))
        self.period=timezone.now().date().replace(day=1)
        self.data={'opening_kopecks':100000,'donations_kopecks':200000,'expenses_kopecks':50000,'monthly_cost_kopecks':100000}

    def test_revision_and_reserve(self):
        with self.assertRaises(Rejected): publish(self.b.pk,self.period,0,self.data)
        first=publish(self.a.pk,self.period,0,self.data)
        result=decorate(first)
        self.assertEqual(result['closing'],'2 500,00')
        self.assertEqual(result['coverage'],'2.5')
        self.assertEqual(result['shortfall'],'500,00')
        self.assertFalse(result['target_met'])
        with self.assertRaises(Rejected): publish(self.a.pk,self.period,0,self.data)
        with self.assertRaises(Rejected): publish(self.a.pk,self.period,1,self.data|{'expenses_kopecks':999999})
        second=publish(self.a.pk,self.period,1,self.data|{'donations_kopecks':300000})
        self.assertTrue(decorate(second)['target_met'])
        self.assertEqual(FinanceReport.objects.count(),2)
        self.assertEqual(AdminAction.objects.filter(action='finance_published').count(),2)
        self.assertFalse(decorate(first)['target_met'])

    def test_member_read_only_and_admin_csrf(self):
        first=publish(self.a.pk,self.period,0,self.data)
        self.assertEqual(self.client.get('/community/finance/').status_code,404)
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get('/community/finance/'),'2 500,00')
        self.assertNotContains(self.client.get('/community/finance/'),'Опубликовать версию')
        self.assertEqual(self.client.post('/community/finance/',{}).status_code,404)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.a.user)
        url='/community/finance/'
        response=c.get(url)
        token=c.cookies['csrftoken'].value
        data={k:str(v/100) for k,v in self.data.items()}|{'period':self.period.isoformat(),'revision':1}
        self.assertEqual(c.post(url,data).status_code,403)
        self.assertEqual(c.post(url,data,HTTP_X_CSRFTOKEN=token).status_code,302)
        self.assertEqual(c.post(url,data,HTTP_X_CSRFTOKEN=token).status_code,409)
        self.client.force_login(self.b.user)
        history=self.client.get(f'/community/finance/{self.period.isoformat()}/history/')
        self.assertEqual(history.status_code,200)
        self.assertEqual([x['revision'] for x in history.context['rows']],[2,1])
        self.assertNotContains(history,'synthetic_fin_admin')


    def test_independent_review_is_exact_revision(self):
        from .finance import review_report
        reviewer=Member.objects.create(active=True,unit=2,role='central_admin',user=get_user_model().objects.create_user(username='synthetic_fin_reviewer'))
        first=publish(self.a.pk,self.period,0,self.data)
        with self.assertRaises(Rejected): review_report(self.a.pk,first.pk,'checked','Self')
        with self.assertRaises(Rejected): review_report(self.b.pk,first.pk,'checked','Forbidden')
        self.client.force_login(reviewer.user)
        self.assertContains(self.client.get('/community/finance/'),'Независимо проверить эту версию')
        self.assertEqual(self.client.post(f'/community/finance/reports/{first.pk}/review/',{'decision':'discrepancy','reason':'Synthetic review'}).status_code,302)
        self.assertEqual(decorate(first)['review_state'],'discrepancy')
        with self.assertRaises(Rejected): review_report(reviewer.pk,first.pk,'checked','Rewrite')
        second=publish(self.a.pk,self.period,1,self.data)
        self.assertEqual(decorate(second)['review_state'],'')
        third=publish(self.a.pk,self.period,2,self.data)
        with self.assertRaises(Rejected): review_report(reviewer.pk,second.pk,'checked','Stale')
        self.assertEqual(review_report(reviewer.pk,third.pk,'checked','Synthetic review').decision,'checked')
        self.client.force_login(self.b.user)
        response=self.client.get('/community/finance/')
        self.assertContains(response,'Версия рассмотрена независимым администратором')
        self.assertNotContains(response,'Synthetic review')
        self.assertNotContains(response,'Независимо проверить эту версию')
