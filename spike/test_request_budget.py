from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import RequestFactory,TransactionTestCase,override_settings
from django.http import HttpResponse
from django.utils import timezone
from .models import RequestBudgetBucket
from .request_budget import BodyLimit,RequestBudget,consume,policy,WINDOW,BUCKETS,anonymous_policies,client_identity

class RequestBudgetTests(TransactionTestCase):
    def test_bounded_fixed_window_and_scope(self):
        anon=SimpleNamespace(is_authenticated=False)
        self.assertEqual(policy(anon,'POST'),(1,30))
        self.assertEqual(policy(anon,'GET'),(0,120))
        user=get_user_model().objects.create_user(username='synthetic_budget')
        key,limit=policy(user,'POST')
        self.assertTrue(2+BUCKETS<=key<2+2*BUCKETS)
        self.assertNotEqual(key,policy(user,'GET')[0])
        for _ in range(3): self.assertIsNone(consume(key,3))
        self.assertGreater(consume(key,3),0)
        self.assertEqual(RequestBudgetBucket.objects.get(pk=key).used,3)
        RequestBudgetBucket.objects.filter(pk=key).update(window_started=timezone.now()-WINDOW-timedelta(seconds=1))
        self.assertIsNone(consume(key,3))
        self.assertEqual(RequestBudgetBucket.objects.get(pk=key).used,1)

    def test_global_anon_budget_and_fail_closed(self):
        factory=RequestFactory()
        request=factory.post('/signup/',data='x=1',content_type='application/x-www-form-urlencoded')
        request.user=SimpleNamespace(is_authenticated=False)
        request.META['HTTP_X_FORWARDED_FOR']='untrusted'
        downstream=lambda req:HttpResponse('ok')
        middleware=RequestBudget(downstream)
        for _ in range(30): self.assertEqual(middleware(request).status_code,200)
        request.META['HTTP_X_FORWARDED_FOR']='different'
        response=middleware(request)
        self.assertEqual(response.status_code,429)
        self.assertIn('Retry-After',response)
        from django.db import OperationalError
        with patch('spike.request_budget.consume',side_effect=OperationalError('private')):
            response=middleware(request)
            self.assertEqual(response.status_code,503)
            self.assertNotContains(response,'private',status_code=503)

    def test_body_limit_before_handler(self):
        f=RequestFactory()
        gate=BodyLimit(lambda req:HttpResponse('ok'))
        valid=f.post('/login/',data='x=1',content_type='application/x-www-form-urlencoded')
        self.assertEqual(gate(valid).status_code,200)
        self.assertEqual(gate(f.post('/login/',data='x'*65537,content_type='application/json')).status_code,413)
        self.assertEqual(gate(f.post('/login/',data={'x':'y'})).status_code,415)
        self.assertEqual(gate(f.get('/?q='+'x'*4097)).status_code,414)
        valid.META['CONTENT_LENGTH']='-1'
        self.assertEqual(gate(valid).status_code,400)
        valid.META.pop('CONTENT_LENGTH')
        self.assertEqual(gate(valid).status_code,411)

    @override_settings(FAIR_ANONYMOUS_BUDGET=True,REQUIRE_SIGNUP_PROXY_IP=True)
    def test_signup_flood_does_not_consume_login_or_recovery_budget(self):
        factory=RequestFactory()
        def request(path,ip='192.0.2.31',method='post'):
            req=getattr(factory,method)(path,HTTP_X_AMHH_CLIENT_IP=ip)
            req.user=SimpleNamespace(is_authenticated=False)
            return req
        middleware=RequestBudget(lambda req:HttpResponse('ok'))
        signup=request('/register/')
        client,aggregate=anonymous_policies(signup)
        for _ in range(6):
            self.assertEqual(middleware(signup).status_code,200)
        for _ in range(12):
            self.assertEqual(middleware(signup).status_code,429)
        self.assertEqual(RequestBudgetBucket.objects.get(pk=aggregate[0]).used,6)
        # A denied client must not charge the aggregate pool. Distinct groups
        # reserve both write and read budgets.
        self.assertEqual(middleware(request('/signup/')).status_code,429)
        self.assertEqual(middleware(request('/login/')).status_code,200)
        self.assertEqual(middleware(request('/account/recover/')).status_code,200)
        self.assertEqual(middleware(request('/login/',method='get')).status_code,200)
        # Saturate signup's reserved aggregate pool, modelling distributed spam.
        for _ in range(aggregate[1]-6):
            self.assertIsNone(consume(*aggregate))
        self.assertEqual(middleware(request('/register/','192.0.2.32')).status_code,429)
        self.assertEqual(middleware(request('/login/','192.0.2.32')).status_code,200)
        self.assertEqual(middleware(request('/account/recover/','192.0.2.32')).status_code,200)
        RequestBudgetBucket.objects.filter(pk__in=[client[0],aggregate[0]]).update(window_started=timezone.now()-WINDOW-timedelta(seconds=1))
        self.assertEqual(middleware(request('/register/')).status_code,200)
        self.assertTrue(signup.amhh_anonymous_budget_checked)

    @override_settings(FAIR_ANONYMOUS_BUDGET=True,REQUIRE_SIGNUP_PROXY_IP=True)
    def test_trusted_client_identity_ipv6_and_spoof_resistance(self):
        factory=RequestFactory()
        def request(ip,forwarded='192.0.2.1'):
            req=factory.post('/register/',HTTP_X_AMHH_CLIENT_IP=ip,HTTP_X_FORWARDED_FOR=forwarded)
            req.user=SimpleNamespace(is_authenticated=False)
            return req
        self.assertEqual(client_identity(request('2001:db8:1::1')),client_identity(request('2001:db8:1::abcd')))
        self.assertNotEqual(client_identity(request('2001:db8:1::1')),client_identity(request('2001:db8:2::1')))
        self.assertEqual(client_identity(request('::ffff:192.0.2.3')),client_identity(request('192.0.2.3')))
        self.assertEqual(anonymous_policies(request('192.0.2.3','192.0.2.8')),anonymous_policies(request('192.0.2.3','192.0.2.9')))
        middleware=RequestBudget(lambda req:HttpResponse('ok'))
        for invalid in ('','garbage','192.0.2.1,192.0.2.2','fe80::1%eth0'):
            self.assertEqual(middleware(request(invalid)).status_code,503)
        self.assertFalse(RequestBudgetBucket.objects.exists())
