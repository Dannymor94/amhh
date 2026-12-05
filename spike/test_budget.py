from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from django.utils import timezone
from .models import Member,BudgetPlan,AdminAction
from .budget import propose,decide,month_offset,decorate
from .finance import publish,reports
from .services import Rejected

class BudgetTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.c=[Member.objects.create(active=True,unit=1,role='central_admin' if i<2 else 'member',user=U.objects.create_user(username='synthetic_budget_'+str(i))) for i in range(3)]
        self.month=timezone.localdate().replace(day=1)
        self.data={'infrastructure':50000,'support':20000,'development':30000,'other':0,'expected_donations':100000}
    def test_independent_approval_and_scope(self):
        row=propose(self.a.pk,self.month,0,self.data)
        with self.assertRaises(Rejected): decide(self.a.pk,row.pk,'approve','Self')
        with self.assertRaises(Rejected): decide(self.c.pk,row.pk,'approve','Forbidden')
        self.client.force_login(self.c.user)
        self.assertNotContains(self.client.get('/community/budget/'),'1 000,00')
        self.assertEqual(self.client.post(f'/community/budget/{row.pk}/action/',{'action':'approve','reason':'No'}).status_code,404)
        self.assertEqual(decide(self.b.pk,row.pk,'approve','Synthetic review').status,'approved')
        self.assertContains(self.client.get('/community/budget/'),'1 000,00')
        with self.assertRaises(Rejected): propose(self.a.pk,self.month,0,self.data)
        second=propose(self.a.pk,self.month,1,self.data|{'other':1000})
        decide(self.a.pk,second.pk,'withdraw','New plan needed')
        self.assertEqual(BudgetPlan.objects.count(),2)
        self.assertEqual(AdminAction.objects.filter(action='budget_approved').count(),1)
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.a.user)
        self.assertEqual(csrf.post('/community/budget/',{}).status_code,403)
    def test_reserve_and_report_reconciliation(self):
        prior=month_offset(self.month,-1)
        actual={'opening_kopecks':200000,'donations_kopecks':200000,'expenses_kopecks':100000,'monthly_cost_kopecks':100000}
        publish(self.a.pk,prior,0,actual)
        publish(self.a.pk,self.month,0,actual)
        row=propose(self.a.pk,self.month,0,self.data)
        result=decorate(row,self.a.pk,True)
        self.assertEqual(result['forecast'],'3 000,00')
        self.assertEqual(result['reserve_gap'],'0,00')
        self.assertEqual(result['variance'],'0,00')
        current=reports(self.a.pk,self.month)['rows'][0]
        self.assertEqual(current['reconciliation'],'mismatch')
        self.assertEqual(current['reconciliation_delta'],'-1 000,00')
        publish(self.a.pk,self.month,1,actual|{'opening_kopecks':300000})
        self.assertEqual(reports(self.a.pk,self.month)['rows'][0]['reconciliation'],'matched')
