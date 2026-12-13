"""D1 repeatable paired server lab; copied unchanged to both exact checkouts.

Run exclusively with Django's isolated synthetic PostgreSQL test database.
No live traffic, background worker, external network, or production claims.
"""
import json
import os
import platform
import time
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client,TransactionTestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from .demo_seed import seed
from .models import Agreement,Application,Listing,Member,RequestBudgetBucket

@override_settings(MIDDLEWARE=[settings.MIDDLEWARE[0],'spike.request_budget.BodyLimit',
    'spike.role_barrier.RoleBarrier',*settings.MIDDLEWARE[1:],'spike.request_budget.RequestBudget'])
class PairedServerLab(TransactionTestCase):
    def test_paired_server(self):
        if os.getenv('GITHUB_ACTIONS')!='true' or connection.settings_dict['NAME']!='test_amhh':
            self.fail('D1 requires isolated CI test database')
        label=os.environ['D1_BLOCK']
        self.assertIn(label,('A1','B1','B2','A2'))
        seed()
        actor=get_user_model().objects.get(username='demo_specialist')
        agreement=Agreement.objects.get(status='completed')
        app=Application.objects.filter(status='pending',member__user=actor).first()
        self.assertIsNotNone(app)
        routes={
            'home':reverse('personal_feed'),
            'market':reverse('opportunities')+'?kind=work',
            'listing':reverse('listing_detail',args=[app.listing_id]),
            'interests':reverse('interests'),
            'inbox':reverse('inbox'),
            'early_chat':reverse('application_chat',args=[app.pk]),
            'later_chat':reverse('thread',args=[agreement.pk]),
        }
        client=Client()
        client.force_login(actor)
        rows={name:{'warmup_ms':[],'samples_ms':[],'queries':None,'bytes':None} for name in routes}
        def request(name,path,field):
            start=time.perf_counter_ns()
            response=client.get(path)
            elapsed=(time.perf_counter_ns()-start)/1e6
            self.assertEqual(response.status_code,200,(label,name,response.status_code))
            rows[name][field].append(round(elapsed,4))
        for _ in range(5):
            for name,path in routes.items(): request(name,path,'warmup_ms')
        # Clear only synthetic request counters BETWEEN timed batches. Every
        # measured request still traverses the actual admission middleware.
        for n in range(50):
            if n%10==0: RequestBudgetBucket.objects.all().delete()
            for name,path in routes.items(): request(name,path,'samples_ms')
        for name,path in routes.items():
            with CaptureQueriesContext(connection) as captured:
                response=client.get(path)
            self.assertEqual(response.status_code,200)
            rows[name]['queries']=len(captured)
            rows[name]['bytes']=len(response.content)
        with connection.cursor() as cur:
            cur.execute('SHOW server_version')
            pg=cur.fetchone()[0]
        record={'block':label,'sha':os.environ['D1_SHA'],'platform':platform.platform(),
            'python':platform.python_version(),'cpu_count':os.cpu_count(),'postgres':pg,
            'fixture':{'members':Member.objects.count(),'listings':Listing.objects.count(),
                       'applications':Application.objects.count(),'agreements':Agreement.objects.count()},
            'middleware':list(settings.MIDDLEWARE),'samples_per_route':50,'routes':rows}
        output=Path(os.environ['D1_OUTPUT'])
        output.mkdir(parents=True,exist_ok=True)
        (output/(label+'.json')).write_text(json.dumps(record,indent=2),encoding='utf-8')
        print('D1_BLOCK_PASS '+label+' sha='+record['sha']+' routes=7 warmup=35 samples=350',flush=True)
