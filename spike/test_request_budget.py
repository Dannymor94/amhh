from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import RequestFactory,TransactionTestCase
from django.http import HttpResponse
from django.utils import timezone
from .models import RequestBudgetBucket
from .request_budget import BodyLimit,RequestBudget,consume,policy,WINDOW,BUCKETS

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
