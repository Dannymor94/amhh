"""UX-LIVE A0 lab baseline; synthetic fixture, no real data or field INP claims."""
import json
import math
import os
import platform
import time
from threading import Event
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection,connections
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

def browser_db_check(query):
    """Run ORM in a separate synchronous thread while Playwright owns the event loop."""
    def run():
        try:
            return query()
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(run).result(timeout=10)

# Test-only response gate. Delay AFTER the real request and database transaction;
# release in finally, with a bounded fallback even if the browser assertion fails.
class HoldFavoriteResponse:
    reached=Event()
    release=Event()
    records=[]
    path=None

    def __init__(self,get_response):
        self.get_response=get_response

    def __call__(self,request):
        response=self.get_response(request)
        response['X-UX-Live-Test-Gate']='installed'
        if request.method=='POST' and request.path==type(self).path:
            type(self).records.append({'action':request.POST.get('action'),
                                       'csrf':bool(request.POST.get('csrfmiddlewaretoken')),
                                       'status':response.status_code})
            type(self).reached.set()
            type(self).release.wait(timeout=8)
        return response

# LiveServer constructs its middleware stack before individual test methods.
# Install the inert-by-default gate at class setup, not with a method override.
@override_settings(MIDDLEWARE=['spike.ux_live_probe.HoldFavoriteResponse',*LAB_MIDDLEWARE])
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


    def test_motion_states(self):
        from playwright.sync_api import expect
        from django.utils import timezone
        from .models import Member
        from .learning import create,change
        from .community import propose
        creds=seed()
        teacher=Member.objects.get(user__username='demo_teacher')
        specialist=Member.objects.get(user__username='demo_specialist')
        today=timezone.localdate()
        group=create(teacher.pk,'Synthetic progress group','Program',10,today,today,'18:00 UTC')
        change(specialist.pk,group.pk,group.revision,'join')
        idea=propose(teacher.pk,'Synthetic progress vote','Proposal for browser test')
        output=Path('ux-audit-evidence/live-motion')
        output.mkdir(parents=True,exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for width,touch,motion,javascript in ((1440,False,'no-preference',True),(390,True,'no-preference',True),(320,True,'reduce',True),(390,True,'reduce',False)):
                    ctx=browser.new_context(viewport={'width':width,'height':900},has_touch=touch,
                                            reduced_motion=motion,java_script_enabled=javascript)
                    try:
                        page=ctx.new_page()
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill('demo_specialist')
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        if javascript and not touch:
                            page.goto(self.live_server_url+'/for-you/')
                            goal=page.locator('a.goal').first
                            self.assertEqual(goal.evaluate('(e)=>getComputedStyle(e).transform'),'none')
                            goal.hover()
                            page.wait_for_function("""()=>getComputedStyle(document.querySelector('a.goal')).boxShadow!=='none'""")
                            bounds=goal.bounding_box()
                            page.mouse.move(bounds['x']+bounds['width']/2,bounds['y']+bounds['height']/2)
                            page.mouse.down()
                            page.wait_for_function("""()=>getComputedStyle(document.querySelector('a.goal')).transform!=='none'""")
                            page.mouse.move(1,1)
                            page.mouse.up()
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        page.goto(self.live_server_url+'/subscriptions/')
                        box=page.locator('input[name=intent][value=hire]')
                        label=box.locator('xpath=ancestor::label')
                        self.assertTrue(label.count()==1)
                        # Native checkbox semantics, selected treatment, no added controls.
                        if javascript:
                            before=label.evaluate('(e)=>getComputedStyle(e).borderColor')
                        if touch: box.tap()
                        else: box.focus();box.press('Space')
                        expect(box).to_be_checked()
                        if javascript:
                            expect(page.locator('#interest-selection-count')).to_have_text('Выбрано: 1 из 6')
                            page.wait_for_function("""(before)=>getComputedStyle(document.querySelector('label:has(input[name=intent]:checked)')).borderColor!==before""",arg=before)
                            self.assertEqual(label.evaluate("(e)=>getComputedStyle(e).transitionDuration").split(', ')[0],'0s' if motion=='reduce' else '0.18s')
                            if not touch:
                                self.assertTrue(box.evaluate("(e)=>e.matches(':focus-visible')"))
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                            page.screenshot(path=str(output/f'interests-{width}-{motion}.png'),full_page=True,animations='disabled')
                            # Profile dropdown animation, reduced motion and keyboard dismissal.
                            menu=page.locator('.account-menu')
                            menu.locator('summary').first.click()
                            expect(menu.locator('.account-panel')).to_be_visible()
                            self.assertEqual(menu.locator('.account-panel').evaluate('(e)=>getComputedStyle(e).animationName'),'none' if motion=='reduce' else 'amhh-panel-in')
                            if not touch:
                                for palette in ('forest','ocean','plum','sand'):
                                    menu.locator('.theme-control summary').click()
                                    page.locator('#appearance-palette').select_option(palette)
                                    for mode in ('light','dark'):
                                        page.locator('#appearance-mode').select_option(mode)
                                        expect(page.locator('html')).to_have_attribute('data-mode',mode)
                                        expect(page.locator('html')).to_have_attribute('data-palette',palette)
                                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                                    page.locator('#appearance-close').click()
                            menu.locator('summary').first.press('Escape')
                            expect(menu.locator('.account-panel')).to_be_hidden()
                        else:
                            # No-JS still permits actual submit with native controls.
                            page.locator('#id_skill').fill('synthetic motion no js')
                            page.get_by_role('button',name='Включить уведомления').click()
                            expect(page.get_by_text('Уведомления по выбранным интересам включены.',exact=True)).to_be_visible()
                        # A3a: real capacity and current step, including no-JS/reduced motion.
                        page.goto(self.live_server_url+reverse('learning_detail',args=[group.pk]))
                        capacity=page.get_by_role('progressbar',name='Занято мест')
                        expect(capacity).to_be_visible()
                        expect(capacity).to_have_attribute('value','1')
                        expect(capacity).to_have_attribute('max','10')
                        expect(page.get_by_role('progressbar',name='Минимум для старта')).to_have_count(0)
                        if javascript:
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                            page.screenshot(path=str(output/f'group-{width}-{motion}.png'),full_page=True,animations='disabled')
                        page.goto(self.live_server_url+reverse('resume_builder')+'?step=1')
                        expect(page.locator('.resume-position span')).to_have_count(5)
                        expect(page.locator('.resume-position span.current')).to_have_count(1)
                        expect(page.locator('.resume-position span').first).to_have_class('current')
                        if javascript:
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        if width==1440 or not javascript:
                            page.goto(self.live_server_url+reverse('community'))
                            article=page.locator('article').filter(has=page.get_by_role('heading',name='Synthetic progress vote',exact=True))
                            article.get_by_role('button',name='Поддержать',exact=True).click()
                            expect(article.get_by_text('Вы поддержали инициативу.',exact=True)).to_be_visible()
                            article.get_by_role('button',name='Отозвать голос',exact=True).click()
                            expect(article.get_by_text('Вы поддержали инициативу.',exact=True)).to_have_count(0)
                    finally: ctx.close()
            finally: browser.close()
        print('LIVE_MOTION_PASS profiles=4 palette_modes=8 native_selection=PASS reduced_motion=PASS',flush=True)
        print('LIVE_PROGRESS_PASS profiles=4 capacity=PASS resume_position=PASS vote_native_nojs=PASS',flush=True)


    def test_native_operation_feedback(self):
        from playwright.sync_api import expect
        from urllib.parse import parse_qs, urlsplit
        from .models import FavoriteListing,SavedSearch,ApplicationMessage,Message
        creds=seed()
        actor=get_user_model().objects.get(username='demo_specialist')
        app=Application.objects.filter(status='pending',member__user=actor).first()
        self.assertIsNotNone(app)
        listing_id=app.listing_id
        agreement_id=Agreement.objects.get(status='completed').pk
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill(actor.username)
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    response=page.goto(self.live_server_url+reverse('listing_detail',args=[listing_id]))
                    self.assertEqual(response.headers.get('x-ux-live-test-gate'),'installed',
                                     'LiveServer must load the test middleware at class setup')
                    # Observe the DOM from inside its own context before navigation commits.
                    # Console events are delivered to Python independently of the old JS context.
                    HoldFavoriteResponse.path=reverse('favorite_listing',args=[listing_id])
                    HoldFavoriteResponse.records.clear()
                    HoldFavoriteResponse.reached.clear()
                    HoldFavoriteResponse.release.clear()
                    page.set_default_timeout(5000)
                    prefix='LIVE_PENDING_OBSERVED '
                    try:
                        with page.expect_console_message(predicate=lambda msg:msg.text.startswith(prefix),timeout=6000) as observed:
                            page.evaluate("""() => {
                              const b=document.querySelector('form[data-live-submit] button[value=add]');
                              const status=document.querySelector('.live-operation-status');
                              const form=b.form;
                              let immediate=null;
                              const observer=new MutationObserver(()=>{
                                if(!status.textContent.includes('Выполняем')||!immediate)return;
                                console.log('LIVE_PENDING_OBSERVED '+JSON.stringify({
                                  ...immediate,pending:form.hasAttribute('data-live-pending'),
                                  submitter:b.hasAttribute('data-live-submitter'),
                                  visible:!!status.getClientRects().length&&getComputedStyle(status).visibility!=='hidden',
                                  text:status.textContent
                                }));
                                observer.disconnect();
                              });
                              observer.observe(status,{childList:true,characterData:true,subtree:true});
                              setTimeout(()=>{
                                b.click();const first=form.hasAttribute('data-live-pending');
                                b.click();immediate={first,second:form.hasAttribute('data-live-pending')};
                              },50);
                            }""")
                        state=json.loads(observed.value.text[len(prefix):])
                        self.assertEqual(state,{'first':True,'second':True,'pending':True,
                                               'submitter':True,'visible':True,'text':'Выполняем действие…'})
                        self.assertTrue(HoldFavoriteResponse.reached.wait(timeout=3),'POST did not reach server')
                        self.assertEqual(HoldFavoriteResponse.records,[{'action':'add','csrf':True,'status':302}])
                    finally:
                        HoldFavoriteResponse.release.set()
                    expect(page.get_by_role('heading',name='Сохранённое',exact=True)).to_be_visible(timeout=10000)
                    expect(page.locator('.live-operation-status')).to_be_hidden()
                    # A returned page must have actual persisted favorite and its remove action.
                    expect(page.get_by_role('button',name='Убрать из избранного',exact=True)).to_be_visible()
                    page.go_back()
                    expect(page.locator('[data-live-pending]')).to_have_count(0)
                    page.goto(self.live_server_url+'/subscriptions/')
                    interest=page.locator('form[data-live-submit]').filter(has=page.locator('#id_skill'))
                    interest.locator('#id_skill').fill('')
                    interest.get_by_role('button',name='Включить уведомления').click()
                    expect(interest).not_to_have_attribute('data-live-pending','')
                    # Cancellation after the document listener must also clear state.
                    page.locator('input[name=intent][value=hire]').check()
                    page.locator('#id_skill').fill('synthetic canceled operation')
                    page.evaluate("""() => {window.addEventListener('submit',e=>e.preventDefault(),{once:true});
                      document.querySelector('form[data-live-submit] button').click()}""")
                    expect(page.locator('[data-live-pending]')).to_have_count(0)
                    expect(page.locator('#id_skill')).to_have_value('synthetic canceled operation')
                    # GET search: native URL and actual applied filter state.
                    page.goto(self.live_server_url+'/?kind=work')
                    page.locator('#q').fill('Python')
                    page.locator('.advanced-filters > summary').click()
                    page.locator('#market-format').select_option('remote')
                    page.get_by_role('button',name='Найти',exact=True).click()
                    expect(page.locator('#market-format')).to_have_value('remote')
                    expect(page.locator('.advanced-filters > summary')).to_contain_text('применены')
                    self.assertEqual(parse_qs(urlsplit(page.url).query)['q'],['Python'])
                    self.assertFalse(page.evaluate(MEASURE)['overflow'])
                    # A2b: exercise actual browser save and CSRF-only removal form,
                    # not a synthetic empty request with missing Content-Length.
                    page.locator('.market-tools > summary').click()
                    page.get_by_role('button',name='Сохранить текущий поиск',exact=True).click()
                    expect(page.get_by_role('heading',name='Сохранённое',exact=True)).to_be_visible()
                    expect(page.get_by_text('Поиск сохранён.',exact=True)).to_be_visible()
                    search_id=browser_db_check(lambda:SavedSearch.objects.values_list('pk',flat=True).get(member__user_id=actor.pk,query__iexact='Python',format='remote'))
                    remove_path=reverse('saved_search_remove',args=[search_id])
                    remove_url=self.live_server_url+remove_path
                    remove_form=page.locator('form[action="'+remove_path+'"]')
                    with page.expect_response(lambda r:r.url==remove_url and r.request.method=='POST') as removal:
                        remove_form.get_by_role('button',name='Удалить поиск',exact=True).click()
                    self.assertEqual(removal.value.status,302)
                    self.assertTrue(parse_qs(removal.value.request.post_data or '').get('csrfmiddlewaretoken'))
                    self.assertTrue(removal.value.request.headers.get('content-type','').startswith('application/x-www-form-urlencoded'))
                    expect(page.get_by_text('Поиск удалён.',exact=True)).to_be_visible()
                    self.assertFalse(browser_db_check(lambda:SavedSearch.objects.filter(pk=search_id).exists()))
                    page.reload()
                    expect(page.get_by_text('Поиск удалён.',exact=True)).to_have_count(0)
                    print('LIVE_SEARCH_RECEIPT_PASS native_csrf_remove=PASS persisted=PASS reload=PASS',flush=True)
                    # A3b: native chat compose, canceled submit and real persisted messages.
                    for route,pk,model,scope in (('application_chat',app.pk,ApplicationMessage,{'application_id':app.pk}),
                                                ('thread',agreement_id,Message,{'agreement_id':agreement_id})):
                        chat_url=self.live_server_url+reverse(route,args=[pk])
                        page.goto(chat_url)
                        form=page.locator('form[data-chat-composer]')
                        body=form.locator('textarea[name=body]')
                        text='Synthetic chat feedback '+route
                        body.fill(text)
                        expect(form.locator('.chat-length')).to_have_text(str(len(text))+' / 2000')
                        page.evaluate("""() => {
                            window.addEventListener('submit',e=>e.preventDefault(),{once:true});
                            document.querySelector('form[data-chat-composer] button').click();
                        }""")
                        expect(form).not_to_have_attribute('data-live-pending','')
                        expect(body).to_have_value(text)
                        self.assertTrue(page.evaluate("""()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true}))"""))
                        self.assertEqual(browser_db_check(lambda:model.objects.filter(**scope,body=text).count()),0)
                        # Simulate a submit event without navigation. No request is
                        # sent by dispatchEvent; this isolates the stale UI state.
                        nonce=form.locator('input[name=nonce]').input_value()
                        page.clock.install()
                        page.evaluate("""() => document.querySelector('form[data-chat-composer]').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))""")
                        expect(form).to_have_attribute('data-live-pending','')
                        page.clock.fast_forward(12050)
                        reset=form.get_by_role('button',name='Снять ожидание',exact=True)
                        expect(reset).to_be_visible()
                        reset.click()
                        expect(form).not_to_have_attribute('data-live-pending','')
                        expect(body).to_have_value(text)
                        expect(form.locator('input[name=nonce]')).to_have_value(nonce)
                        self.assertEqual(browser_db_check(lambda:model.objects.filter(**scope,body=text).count()),0)
                        form.get_by_role('button',name='Отправить',exact=True).click()
                        expect(page.locator('.bubble.mine').get_by_text(text,exact=True)).to_be_visible()
                        self.assertTrue(page.url.endswith('#chat-end'),page.url)
                        expect(page.locator('form[data-chat-composer] textarea')).to_have_value('')
                        self.assertEqual(browser_db_check(lambda:model.objects.filter(**scope,body=text).count()),1)
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                    print('LIVE_CHAT_COMPOSER_PASS both_stages=PASS canceled=PASS stale_reset=PASS guard=PASS anchor=PASS persisted=PASS',flush=True)
                finally:
                    HoldFavoriteResponse.release.set()
                    HoldFavoriteResponse.path=None
                    ctx.close()
            finally: browser.close()
        self.assertEqual(HoldFavoriteResponse.records,[{'action':'add','csrf':True,'status':302}])
        self.assertEqual(FavoriteListing.objects.filter(member__user=actor,listing_id=listing_id).count(),1)
        print('LIVE_NATIVE_FEEDBACK_PASS pending=PASS duplicate=PASS submitter=PASS native_validation=PASS canceled=PASS history=PASS search=PASS persisted=PASS',flush=True)
