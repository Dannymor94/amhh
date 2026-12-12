"""UX-LIVE A0 lab baseline; synthetic fixture, no real data or field INP claims."""
import json
import math
import os
import platform
import time
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, LiveServerTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from playwright.sync_api import sync_playwright
from .demo_seed import seed
from .models import Agreement, Application, Listing
from .ux_audit_probe import MEASURE

# Exercise request-budget, role barrier and body limits in an isolated HTTP lab.
# Not full RC2 HTTPS/ProxyGate/shared-host acceptance.
LAB_MIDDLEWARE=['spike.request_budget.BodyLimit','spike.role_barrier.RoleBarrier',
                *settings.MIDDLEWARE,'spike.request_budget.RequestBudget']

def summary(values):
    ordered=sorted(values)
    return {'n':len(ordered),**{f'p{p}':round(ordered[max(0,math.ceil(len(ordered)*p/100)-1)],2)
                                 for p in (50,75,95)}}

@override_settings(MIDDLEWARE=LAB_MIDDLEWARE)
class LiveBaseline(LiveServerTestCase):
    def test_baseline(self):
        creds=seed()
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
        output=Path('ux-audit-evidence/live-baseline')
        output.mkdir(parents=True,exist_ok=True)
        data={'sha':os.getenv('GITHUB_SHA','local-unverified'),'profile':'synthetic loopback HTTP; RC2 application middleware only; no TLS/proxy/shared-host acceptance',
              'platform':platform.platform(),'cpu_count':os.cpu_count(),
              'fixture':{'listings':Listing.objects.count(),'applications':Application.objects.count()},
              'browser':{},'navigation':[],'interaction':[],'server':[]}
        # In-process HTTP-stack queries, separate from browser timings; record counts, not SQL or credentials.
        client=Client()
        client.force_login(actor)
        for name,path in routes.items():
            samples=[]
            for _ in range(5):
                started=time.perf_counter()
                with CaptureQueriesContext(connection) as captured:
                    response=client.get(path)
                self.assertEqual(response.status_code,200,(name,response.status_code))
                samples.append({'ms':round((time.perf_counter()-started)*1000,2),'queries':len(captured),
                                'bytes':len(response.content)})
            row={'screen':name,'samples':samples,'first_ms':samples[0]['ms'],'repeat_ms':summary([s['ms'] for s in samples[1:]]),
                 'queries':summary([s['queries'] for s in samples])}
            data['server'].append(row)
            print('LIVE_BASELINE_SERVER '+json.dumps({k:v for k,v in row.items() if k!='samples'}),flush=True)
        # Separate budget windows for lab phases; no mutation of business state.
        from .models import RequestBudgetBucket
        RequestBudgetBucket.objects.all().delete()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            data['browser']={'version':browser.version,'engine':'chromium/chrome'}
            try:
                for width,height,touch in ((1440,900,False),(390,844,True)):
                    ctx=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,is_mobile=touch)
                    try:
                        page=ctx.new_page()
                        page.set_default_timeout(10000)
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill(actor.username)
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        for name,path in routes.items():
                            samples=[]
                            for repeat in range(5):
                                response=page.goto(self.live_server_url+path,wait_until='load')
                                self.assertEqual(response.status,200,(name,width,response.status))
                                timing=page.evaluate("""() => {const t=performance.getEntriesByType('navigation')[0];return {
                                  ttfb:t.responseStart-t.requestStart,dom:t.domContentLoadedEventEnd-t.startTime,
                                  load:t.loadEventEnd-t.startTime,resources:performance.getEntriesByType('resource').length};}""")
                                self.assertTrue(all(math.isfinite(v) and v>=0 for v in timing.values()),timing)
                                samples.append(timing)
                                measure=page.evaluate(MEASURE)
                                self.assertFalse(measure['overflow'],(name,width))
                                if repeat==0: page.screenshot(path=str(output/f'{name}-{width}.png'),full_page=True,animations='disabled')
                            row={'screen':name,'width':width,'height':height,'touch':touch,'samples':samples,
                                 'first_navigation_ms':samples[0],
                                 'repeat_ttfb_ms':summary([s['ttfb'] for s in samples[1:]]),'repeat_dom_ms':summary([s['dom'] for s in samples[1:]]),
                                 'repeat_load_ms':summary([s['load'] for s in samples[1:]]),'controls':measure['controls']}
                            data['navigation'].append(row)
                            print('LIVE_BASELINE_NAV '+json.dumps({k:v for k,v in row.items() if k!='samples'}),flush=True)
                        page.goto(self.live_server_url+routes['interests'])
                        box=page.locator('input[name=intent][value=hire]')
                        # A real Playwright click/tap; two rAFs are a conservative next-frame proxy,
                        # not field INP or a measurement of backend response latency.
                        page.evaluate("""() => {window.liveSamples=[];const b=document.querySelector('input[name=intent][value=hire]');
                          b.addEventListener('click',e=>{if(!e.isTrusted)return;const start=performance.now();
                            requestAnimationFrame(()=>requestAnimationFrame(()=>window.liveSamples.push(performance.now()-start)));});}""")
                        for n in range(100):
                            before=box.is_checked()
                            if touch: box.tap()
                            else: box.click()
                            self.assertNotEqual(box.is_checked(),before)
                            page.wait_for_function('(n)=>window.liveSamples.length===n',arg=n+1)
                        values=page.evaluate('window.liveSamples')
                        self.assertEqual(len(values),100)
                        row={'control':'interest-checkbox','width':width,'touch':touch,
                             'metric':'trusted-click-handler-to-second-rAF-ms (lab proxy, not INP)',
                             'samples':values,'ms':summary(values)}
                        data['interaction'].append(row)
                        print('LIVE_BASELINE_INTERACTION '+json.dumps({k:v for k,v in row.items() if k!='samples'}),flush=True)
                    finally: ctx.close()
            finally: browser.close()
        (output/'baseline.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        print('LIVE_BASELINE_PASS screens=7 profiles=2 nav_samples=70 server_samples=35 interaction_samples=200',flush=True)
