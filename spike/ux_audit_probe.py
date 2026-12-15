"""Read-only UX measurements on synthetic PostgreSQL fixture, not accessibility certification."""
import json
from pathlib import Path
from django.test import LiveServerTestCase
from playwright.sync_api import sync_playwright
from .demo_seed import seed
from .models import Member,Listing

MEASURE = """() => {
 const main=document.querySelector('main');
 const visible=e=>{
   if(!e.getClientRects().length||getComputedStyle(e).visibility==='hidden'||e.disabled)return false;
   for(let d=e.closest('details:not([open])');d;d=d.parentElement.closest('details:not([open])')){
     if(!d.querySelector(':scope > summary')?.contains(e))return false;
   }
   return true;
 };
 const controls=[...main.querySelectorAll('a[href],button,input:not([type=hidden]),select,textarea,summary')].filter(visible);
 const label=e=>(e.innerText||e.getAttribute('aria-label')||e.placeholder||e.name||e.tagName).trim().replace(/\\s+/g,' ');
 const nav=[...document.querySelectorAll('nav.nav a,nav.bottom a')].filter(visible).map(label);
 const body=controls.filter(e=>!e.closest('header'));
 const first=main.querySelector('#market-results')||[...main.querySelectorAll('h2')].find(e=>e.textContent.trim()==='Объявления');
 const result=first&&first.nextElementSibling;
 const options=id=>[...(document.getElementById(id)?.options||[])].map(e=>e.value);
 return {nav,controls:body.length,first_view:body.filter(e=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight}).length,
  headings:[...main.querySelectorAll('h1,h2')].filter(visible).map(label),
  links:body.filter(e=>e.matches('a')).map(e=>({label:label(e),path:e.getAttribute('href')})),
  actions:body.filter(e=>e.matches('button,summary')).map(label),
  result_y:result?Math.round(result.getBoundingClientRect().top+scrollY):null,
  viewport:innerHeight,height:document.documentElement.scrollHeight,
  format:options('market-format'),direction:options('kind'),
  overflow:document.documentElement.scrollWidth>innerWidth};
}"""

class UXAudit(LiveServerTestCase):
    def test_role_visibility_and_click_paths(self):
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        measurements=[]
        clicks=[]
        routes={'home':'/for-you/','work':'/?kind=work','learning':'/?kind=learning','workspace':'/me/','more':'/more/'}
        users=['demo_specialist','demo_employer','demo_teacher','demo_learner_1','demo_rep','demo_admin','demo_pending']
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for user in users:
                    ctx=browser.new_context(viewport={'width':1440,'height':900})
                    try:
                        page=ctx.new_page()
                        page.set_default_timeout(10000)
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill(user)
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        self.assertEqual(page.locator('.identity').inner_text(),user)
                        if user=='demo_pending':
                            statuses={path:page.request.get(self.live_server_url+path).status for path in ['/','/more/','/operations/','/membership/','/membership/status/']}
                            print('UX_SCOPE '+json.dumps({'user':user,'status':statuses}),flush=True)
                            self.assertEqual(statuses['/membership/status/'],200)
                            self.assertTrue(all(statuses[path]==404 for path in ('/','/more/','/operations/','/membership/')))
                            continue
                        for path in ['/operations/','/membership/']:
                            status=page.request.get(self.live_server_url+path).status
                            expected=200 if user=='demo_admin' or path=='/membership/' and user=='demo_rep' else 404
                            print('UX_SCOPE '+json.dumps({'user':user,'path':path,'status':status}),flush=True)
                            self.assertEqual(status,expected)
                        for width,height in [(1440,900),(390,844)]:
                            page.set_viewport_size({'width':width,'height':height})
                            for name,path in routes.items():
                                response=page.goto(self.live_server_url+path)
                                self.assertEqual(response.status,200,(user,path))
                                data=page.evaluate(MEASURE)
                                data.update(user=user,screen=name,width=width)
                                self.assertFalse(data['overflow'],(user,name,width))
                                if name=='more':
                                    self.assertLessEqual(data['controls'],6,(user,width,data))
                                if width==390 and name in ('work','learning'):
                                    self.assertLessEqual(data['result_y'],650,(user,name,data))
                                if width==390 and name=='workspace' and user=='demo_employer':
                                    self.assertLessEqual(data['controls'],20,data)
                                measurements.append(data)
                                print('UX_MEASURE '+json.dumps({k:v for k,v in data.items() if k not in ('links','actions','headings')},ensure_ascii=False),flush=True)
                                if name=='more' and width==1440:
                                    print('UX_MENU '+json.dumps({'user':user,'links':data['links']},ensure_ascii=False),flush=True)
                                if user in ('demo_specialist','demo_admin') and name in ('home','work','learning','workspace','more'):
                                    page.screenshot(path=str(output/f'{user}-{name}-{width}.png'),full_page=True,animations='disabled')
                        page.set_viewport_size({'width':1440,'height':900})
                        page.goto(self.live_server_url+'/more/')
                        for summary in page.locator('.context-menu details > summary').all(): summary.click()
                        self.assertEqual(page.locator('.context-menu a:visible').count(),21 if user=='demo_admin' else 19 if user=='demo_rep' else 17)
                        page.goto(self.live_server_url+'/?kind=work')
                        page.locator('.advanced-filters summary').first.click()
                        self.assertEqual(page.locator('#market-format option').evaluate_all('(es)=>es.map(e=>e.value)'),['all','remote','onsite','hybrid','unspecified'])
                        self.assertTrue(page.locator('#market-region').is_visible())
                        self.assertFalse(page.locator('#pay-min').is_visible())
                        page.locator('.advanced-filters details > summary').click()
                        self.assertTrue(page.locator('#pay-min').is_visible())
                        page.goto(self.live_server_url+'/?kind=learning')
                        page.locator('.advanced-filters summary').first.click()
                        self.assertEqual(page.locator('#market-format option').evaluate_all('(es)=>es.map(e=>e.value)'),['all','course','mentoring','unspecified'])
                        for name,navlabel,selector in [('create_resume','Работа','a[href="/me/resume/"]'),('create_learning','Обучение','a[href$="intent=seek_learning"]'),('profile','Ещё','a[href="/me/resume/"]'),('groups','Обучение','a[href="/learning/groups/"]')]:
                            page.goto(self.live_server_url+'/for-you/')
                            page.locator('nav.nav').get_by_role('link',name=navlabel,exact=True).click()
                            page.locator('main').locator(selector).first.click()
                            expected={'create_resume':'/me/resume/','create_learning':'/listings/new/?intent=seek_learning','profile':'/me/resume/','groups':'/learning/groups/'}[name]
                            self.assertEqual(page.url.split(self.live_server_url)[-1],expected)
                            clicks.append({'user':user,'task':name,'clicks':2,'end':expected})
                        page.goto(self.live_server_url+'/for-you/')
                        page.locator('nav.nav').get_by_role('link',name='Отклики',exact=True).click()
                        clicks.append({'user':user,'task':'workspace','clicks':1,'end':page.url.split(self.live_server_url)[-1]})
                    finally: ctx.close()
            finally: browser.close()
        (output/'measurements.json').write_text(json.dumps({'measurements':measurements,'clicks':clicks},ensure_ascii=False,indent=2),encoding='utf-8')
        for c in clicks: print('UX_CLICKS '+json.dumps(c,ensure_ascii=False),flush=True)
        print(f'UX_AUDIT_COMPLETE measurements={len(measurements)} click_paths={len(clicks)}',flush=True)

    def test_context_v2_forms_chat_operations(self):
        from .models import Agreement,Message
        from playwright.sync_api import expect
        creds=seed()
        agreement=Agreement.objects.get(status='completed')
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for username in ('demo_specialist','demo_admin'):
                    ctx=browser.new_context(viewport={'width':390,'height':844})
                    try:
                        page=ctx.new_page()
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill(username)
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        if username=='demo_admin':
                            page.goto(self.live_server_url+'/operations/')
                            expect(page.get_by_role('link',name='Ошибки и восстановление')).to_be_hidden()
                            expect(page.get_by_role('link',name='Правила автоматизации')).to_be_hidden()
                            page.get_by_text('Управление и отчёты',exact=True).press('Enter')
                            expect(page.get_by_role('link',name='Правила автоматизации')).to_be_visible()
                            expect(page.get_by_role('link',name='Ошибки и восстановление')).to_be_visible()
                            self.assertEqual(page.locator('.context-menu a[href]').count(),8)
                            page.screenshot(path=str(output/'v2-operations-mobile.png'),full_page=True)
                            continue
                        page.goto(self.live_server_url+'/listings/new/?intent=seek_learning')
                        expect(page.locator('#id_intent')).to_have_value('seek_learning')
                        expect(page.locator('#id_title')).to_be_visible()
                        expect(page.locator('#id_pay_min')).to_be_hidden()
                        self.assertEqual(page.locator('input[name=publish_nonce]').count(),1)
                        page.screenshot(path=str(output/'v2-editor-mobile.png'),full_page=True)
                        page.get_by_label('Чему хочу научиться').fill('Синтетический запрос UX v2')
                        page.get_by_label('Цель обучения и пожелания').fill('Проверка формы')
                        page.get_by_text('Условия оплаты обучения',exact=True).press('Enter')
                        expect(page.locator('#id_pay_min')).to_be_hidden()
                        page.locator('#id_pay_mode').select_option('range')
                        expect(page.locator('#id_pay_min')).to_be_visible()
                        page.locator('#id_pay_min').fill('1')
                        page.get_by_role('button',name='Сохранить и опубликовать').click()
                        expect(page.locator('#id_pay_min')).to_be_visible()
                        expect(page.locator('#id_title')).to_have_value('Синтетический запрос UX v2')
                        expect(page.locator('.errorlist').first).to_be_visible()
                        page.locator('#id_pay_mode').select_option('unspecified')
                        expect(page.locator('#id_pay_min')).to_be_hidden()
                        page.get_by_role('button',name='Сохранить и опубликовать').click()
                        expect(page.get_by_role('heading',name='Синтетический запрос UX v2')).to_be_visible()
                        page.goto(self.live_server_url+f'/agreements/{agreement.pk}/thread/')
                        expect(page.get_by_role('heading',name='Сообщения')).to_be_visible()
                        expect(page.get_by_label('Сообщение')).to_be_visible()
                        self.assertLess(page.get_by_role('heading',name='Сообщения').bounding_box()['y'],page.get_by_role('heading',name='Этапы сотрудничества').bounding_box()['y'])
                        page.get_by_label('Сообщение').fill('Синтетическая проверка UX v2')
                        page.get_by_role('button',name='Отправить',exact=True).click()
                        expect(page.get_by_text('Синтетическая проверка UX v2',exact=True)).to_be_visible()
                        page.screenshot(path=str(output/'v2-chat-mobile.png'),full_page=True)
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                    finally: ctx.close()
            finally: browser.close()
        self.assertEqual(Listing.objects.filter(title='Синтетический запрос UX v2').count(),1)
        self.assertEqual(Message.objects.filter(agreement=agreement,body='Синтетическая проверка UX v2').count(),1)
        print('UX_CONTEXT_V2_FORM_CHAT_OPERATIONS_PASS',flush=True)

    def test_context_v2_replies_and_membership(self):
        from .models import Application,MembershipDecision
        from .membership import issue,register
        from playwright.sync_api import expect
        creds=seed()
        specialist=Member.objects.get(user__username='demo_specialist')
        rep=Member.objects.get(user__username='demo_rep')
        pending=Member.objects.get(user__username='demo_pending')
        rejected=register(issue(rep.pk,2),'synthetic_reject_v2',creds['password'])
        outside=register(issue(Member.objects.get(user__username='demo_admin').pk,3),'synthetic_other_unit_v2',creds['password'])
        listings=[Listing.objects.get(title=title) for title in ('Создание макета (демо)','Практикум Python (демо)')]
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for username in ('demo_specialist','demo_rep','demo_pending'):
                    ctx=browser.new_context(viewport={'width':390,'height':844})
                    try:
                        page=ctx.new_page()
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill(username)
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        if username=='demo_specialist':
                            for i,listing in enumerate(listings):
                                page.goto(self.live_server_url+f'/listings/{listing.pk}/')
                                expect(page.locator('#reply-body')).to_be_hidden()
                                if i:
                                    page.get_by_text('Добавить сообщение (необязательно)',exact=True).press('Enter')
                                    page.locator('#reply-body').fill('Синтетическое сообщение к отклику')
                                else:
                                    page.screenshot(path=str(output/'v2-reply-mobile.png'),full_page=True)
                                page.get_by_role('button',name='Откликнуться',exact=True).click()
                                expect(page.get_by_text('Отклик отправлен.',exact=True)).to_be_visible()
                            self.assertEqual(page.request.get(self.live_server_url+'/membership/').status,404)
                        elif username=='demo_rep':
                            page.goto(self.live_server_url+'/membership/')
                            expect(page.get_by_role('heading',name='Ожидают подтверждения')).to_be_visible()
                            expect(page.get_by_label('Номер юнита')).to_be_hidden()
                            expect(page.get_by_text('synthetic_other_unit_v2',exact=True)).to_have_count(0)
                            page.screenshot(path=str(output/'v2-membership-mobile.png'),full_page=True)
                            card=page.locator('article').filter(has=page.get_by_role('heading',name='demo_pending',exact=True))
                            with page.expect_navigation(wait_until='domcontentloaded') as navigation:
                                card.get_by_role('button',name='Подтвердить',exact=True).click()
                            self.assertEqual(navigation.value.status,200)
                            expect(page.get_by_role('heading',name='demo_pending',exact=True)).to_have_count(0)
                            card=page.locator('article').filter(has=page.get_by_role('heading',name='synthetic_reject_v2',exact=True))
                            expect(card.get_by_role('heading',name='synthetic_reject_v2',exact=True)).to_be_visible()
                            expect(card.get_by_role('button',name='Отклонить',exact=True)).to_have_count(0)
                            card.get_by_text('Отклонить заявку',exact=True).press('Enter')
                            card.get_by_role('button',name='Отклонить',exact=True).click()
                            expect(page.get_by_text('Нет заявок, ожидающих подтверждения.')).to_be_visible()
                            expect(page.locator('#id_unit')).to_be_hidden()
                            expect(page.get_by_role('button',name='Создать ссылку-приглашение')).to_be_visible()
                        else:
                            self.assertEqual(page.request.get(self.live_server_url+'/').status,200)
                            self.assertEqual(page.request.get(self.live_server_url+'/membership/').status,404)
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                    finally: ctx.close()
            finally: browser.close()
        self.assertEqual(Application.objects.filter(member=specialist,listing=listings[0]).count(),1)
        self.assertEqual(Application.objects.filter(member=specialist,listing=listings[1]).count(),1)
        pending.refresh_from_db()
        rejected.refresh_from_db()
        outside.refresh_from_db()
        self.assertTrue(pending.active)
        self.assertFalse(rejected.active)
        self.assertFalse(outside.active)
        self.assertTrue(MembershipDecision.objects.get(member=pending).approved)
        self.assertFalse(MembershipDecision.objects.get(member=rejected).approved)
        self.assertFalse(MembershipDecision.objects.filter(member=outside).exists())
        print('UX_CONTEXT_V2_REPLY_MEMBERSHIP_PASS quick_reply_clicks=1 approval_clicks=1 rejection_clicks=2',flush=True)

    def test_context_v2_mobile_theme_matrix(self):
        from .models import Agreement
        from playwright.sync_api import expect
        creds=seed()
        agreement=Agreement.objects.get(status='completed')
        listing=Listing.objects.get(title='Создание макета (демо)')
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        checks=[]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for username,routes in (
                    ('demo_specialist',{'editor':'/listings/new/?intent=seek_learning','reply':f'/listings/{listing.pk}/','chat':f'/agreements/{agreement.pk}/thread/'}),
                    ('demo_admin',{'operations':'/operations/','membership':'/membership/'}),
                ):
                    ctx=browser.new_context(viewport={'width':390,'height':844})
                    try:
                        page=ctx.new_page()
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill(username)
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        for palette in ('forest','ocean','plum','sand'):
                            for mode in ('light','dark'):
                                page.locator('.account-menu > summary').click()
                                page.locator('.theme-control summary').click()
                                page.locator('#appearance-palette').select_option(palette)
                                page.locator('#appearance-mode').select_option(mode)
                                page.locator('.theme-control summary').click()
                                expect(page.locator('.theme-panel')).to_be_hidden()
                                for name,path in routes.items():
                                    response=page.goto(self.live_server_url+path)
                                    self.assertEqual(response.status,200)
                                    self.assertEqual(page.locator('html').get_attribute('data-palette'),palette)
                                    self.assertEqual(page.locator('html').get_attribute('data-mode'),mode)
                                    for width,height in ((360,800),(390,844),(1440,900)):
                                        page.set_viewport_size({'width':width,'height':height})
                                        result=page.evaluate("""() => {
                                            const mobile=innerWidth<=720,nav=document.querySelector(mobile?'nav.bottom':'nav.nav');
                                            const links=[...nav.querySelectorAll('a')],ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
                                            const sizes=links.map(e=>{const r=e.getBoundingClientRect();return Math.min(r.width,r.height)});
                                            return {overflow:document.documentElement.scrollWidth>innerWidth,active:nav.querySelectorAll('[aria-current=page]').length,duplicates:ids.length!==new Set(ids).size,count:links.length,min:Math.min(...sizes)};
                                        }""")
                                        self.assertFalse(result['overflow'],(name,width,palette,mode,result))
                                        self.assertFalse(result['duplicates'],(name,width,palette,mode,result))
                                        self.assertEqual(result['active'],0 if width<=720 and name in {'operations','membership'} else 1,(name,width,palette,mode,result))
                                        self.assertEqual(result['count'],5 if width<=720 else 6)
                                        self.assertGreaterEqual(result['min'],44)
                                        checks.append({'screen':name,'width':width,'palette':palette,'mode':mode,**result})
                                        if width==390 and palette in ('forest','plum'):
                                            page.screenshot(path=str(output/f'v2-{name}-{palette}-{mode}.png'),full_page=True,animations='disabled')
                                    page.set_viewport_size({'width':390,'height':844})
                        page.goto(self.live_server_url+'/more/')
                        nav=page.locator('nav.bottom')
                        nav.get_by_role('link',name='Работа',exact=True).focus()
                        page.keyboard.press('Enter')
                        expect(page).to_have_url(self.live_server_url+'/?kind=work')
                        expect(nav.get_by_role('link',name='Работа',exact=True)).to_have_attribute('aria-current','page')
                        page.locator('.mobilebrand').click()
                        expect(page).to_have_url(self.live_server_url+'/for-you/')
                        expect(nav.get_by_role('link',name='Главная',exact=True)).to_have_attribute('aria-current','page')
                    finally: ctx.close()
            finally: browser.close()
        self.assertEqual(len(checks),120)
        (output/'v2-theme-matrix.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'UX_CONTEXT_V2_THEME_MATRIX_PASS checks={len(checks)}',flush=True)

    def test_final_fix_theme_edit_and_history(self):
        from playwright.sync_api import expect
        creds=seed()
        own=Listing.objects.get(title='Ищу работу Python-разработчиком (демо)')
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':320,'height':640},has_touch=True,is_mobile=True)
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_specialist')
                    page.locator('.account-menu > summary').tap()
                    summary=page.locator('.theme-control summary')
                    panel=page.locator('.theme-panel')
                    for width in (320,360,390,720):
                        page.set_viewport_size({'width':width,'height':640})
                        summary.tap()
                        expect(panel).to_be_visible()
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        summary.tap()
                        expect(panel).to_be_hidden()
                        summary.press('Enter')
                        expect(panel).to_be_visible()
                        page.locator('#appearance-palette').focus()
                        page.keyboard.press('Escape')
                        expect(panel).to_be_hidden()
                        expect(summary).to_be_focused()
                        summary.tap()
                        page.get_by_role('button',name='Готово',exact=True).tap()
                        expect(panel).to_be_hidden()
                    page.set_viewport_size({'width':390,'height':844})
                    page.goto(self.live_server_url+f'/listings/{own.pk}/edit/')
                    expect(page.get_by_role('heading',name='Редактировать поиск работы')).to_be_visible()
                    expect(page.locator('#id_revision')).to_have_count(1)
                    expect(page.locator('#id_publish_nonce')).to_have_count(0)
                    expect(page.get_by_role('button',name='В черновики')).to_have_count(0)
                    expect(page.locator('#id_pay_min')).to_be_hidden()
                    page.get_by_text('Желаемая зарплата',exact=True).click()
                    page.locator('#id_pay_mode').select_option('range')
                    page.locator('#id_pay_min').fill('-1')
                    page.get_by_text('Желаемая зарплата',exact=True).click()
                    expect(page.locator('#id_pay_min')).to_be_hidden()
                    page.get_by_role('button',name='Сохранить',exact=True).click()
                    expect(page.locator('#id_pay_min')).to_be_visible()
                    self.assertFalse(page.locator('#id_pay_min').evaluate('(e)=>e.validity.valid'))
                    page.locator('#id_pay_mode').select_option('unspecified')
                    page.get_by_label('Желаемая должность').fill('Синтетическое редактирование UX')
                    page.get_by_role('button',name='Сохранить',exact=True).click()
                    expect(page.get_by_role('heading',name='Синтетическое редактирование UX')).to_be_visible()
                finally: ctx.close()
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_employer')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.goto(self.live_server_url+'/me/')
                    expect(page.locator('#incoming').get_by_text('Разработчик Python (демо)',exact=True)).to_be_visible()
                    expect(page.locator('#incoming').get_by_text('Завершённый проект (демо)',exact=True)).to_have_count(0)
                    expect(page.locator('#incoming_history').get_by_text('Завершённый проект (демо)',exact=True)).to_be_hidden()
                    page.locator('#incoming_history summary').click()
                    expect(page.locator('#incoming_history').get_by_text('Завершённый проект (демо)',exact=True)).to_be_visible()
                finally: ctx.close()
            finally: browser.close()
        own.refresh_from_db()
        self.assertEqual(own.title,'Синтетическое редактирование UX')
        self.assertEqual(own.intent,'seek_job')
        print('UX_FINAL_FIX_THEME_EDIT_HISTORY_PASS',flush=True)

    def test_vacancy_employer_end_to_end(self):
        from playwright.sync_api import expect
        creds=seed()
        existing=Listing.objects.get(title='Разработчик Python (демо)')
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                owner=browser.new_context(viewport={'width':390,'height':844})
                worker=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=owner.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_employer')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.locator('nav.bottom').get_by_role('link',name='Работа',exact=True).click()
                    page.get_by_role('link',name='Создать вакансию',exact=True).click()
                    expect(page.get_by_role('heading',name='Создать вакансию',exact=True)).to_be_visible()
                    expect(page.locator('#id_kind')).to_be_hidden()
                    expect(page.locator('#id_intent')).to_have_value('hire')
                    page.get_by_label('Название должности').fill('Синтетическая вакансия UX')
                    expect(page.locator('#id_pay_min')).to_be_hidden()
                    page.get_by_label('Условия зарплаты').select_option('fixed')
                    expect(page.locator('#id_pay_min')).to_be_visible()
                    expect(page.locator('#id_pay_max')).to_be_hidden()
                    page.get_by_label('Условия зарплаты').select_option('range')
                    expect(page.locator('#id_pay_max')).to_be_visible()
                    expect(page.locator('#id_pay_unit')).to_have_value('month')
                    page.locator('#id_pay_min').fill('80000')
                    page.locator('#id_pay_max').fill('120000')
                    page.locator('#id_format').select_option('remote')
                    page.get_by_label('Описание вакансии').fill('Задачи и требования')
                    page.get_by_label('Навыки через запятую').fill('Python')
                    page.screenshot(path=str(output/'vacancy-create-mobile.png'),full_page=True)
                    page.get_by_role('button',name='Предпросмотр вакансии').click()
                    expect(page.get_by_role('heading',name='Предпросмотр вакансии')).to_be_visible()
                    expect(page.get_by_text('80 000–120 000 ₽ за месяц',exact=True)).to_be_visible()
                    page.screenshot(path=str(output/'vacancy-preview-mobile.png'),full_page=True)
                    page.get_by_role('button',name='Вернуться к редактированию').click()
                    expect(page.get_by_label('Название должности')).to_have_value('Синтетическая вакансия UX')
                    expect(page.locator('#id_pay_max')).to_have_value('120000')
                    page.get_by_role('button',name='Предпросмотр вакансии').click()
                    page.get_by_role('button',name='Опубликовать вакансию').click()
                    expect(page.get_by_role('heading',name='Синтетическая вакансия UX')).to_be_visible()
                    url=page.url
                    candidate=worker.new_page()
                    candidate.goto(self.live_server_url+'/login/')
                    candidate.locator('#id_username').fill('demo_specialist')
                    candidate.locator('#id_password').fill(creds['password'])
                    candidate.get_by_role('button',name='Войти',exact=True).click()
                    candidate.goto(url)
                    expect(candidate.get_by_role('heading',name='Описание вакансии')).to_be_visible()
                    expect(candidate.get_by_role('link',name='Смотреть отклики')).to_have_count(0)
                    candidate.get_by_role('button',name='Откликнуться',exact=True).click()
                    expect(candidate.get_by_text('Отклик отправлен.',exact=True)).to_be_visible()
                    candidate.screenshot(path=str(output/'vacancy-candidate-mobile.png'),full_page=True)
                    page.goto(self.live_server_url+'/me/?domain=work#vacancies')
                    card=page.locator('#vacancies article').filter(has=page.get_by_role('heading',name='Синтетическая вакансия UX',exact=True))
                    expect(card.locator('dd').nth(1)).to_have_text('1')
                    page.screenshot(path=str(output/'vacancy-workspace-mobile.png'),full_page=True)
                    card.get_by_role('link',name='Смотреть отклики').click()
                    expect(page.get_by_role('heading',name='Отклики на вакансию')).to_be_visible()
                    expect(page.locator('#incoming article')).to_have_count(1)
                    expect(page.locator('#incoming').get_by_text(existing.title,exact=True)).to_have_count(0)
                    self.assertEqual(candidate.request.get(page.url).status,404)
                    expect(page.locator('#incoming').get_by_role('link',name='Демонстрационный специалист')).to_be_visible()
                    scoped_url=page.url
                    page.locator('#incoming').get_by_role('button',name='Принять отклик').click()
                    expect(page).to_have_url(scoped_url)
                    expect(page.locator('#incoming article')).to_have_count(0)
                    expect(page.locator('#agreements').get_by_role('link',name='Открыть договорённость')).to_be_visible()
                    page.locator('#incoming_history summary').click()
                    expect(page.locator('#incoming_history').get_by_text('Принят',exact=True)).to_be_visible()
                    page.screenshot(path=str(output/'vacancy-accepted-mobile.png'),full_page=True)
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                finally: owner.close();worker.close()
            finally: browser.close()
        vacancy=Listing.objects.get(title='Синтетическая вакансия UX')
        self.assertEqual((vacancy.intent,vacancy.pay_min,vacancy.pay_max),('hire',80000,120000))
        print('VACANCY_EMPLOYER_E2E_PASS',flush=True)

    def test_vacancy_lifecycle_browser(self):
        from playwright.sync_api import expect
        from .account import publish
        from .models import Member
        creds=seed()
        employer=Member.objects.get(user__username='demo_employer')
        draft=publish(employer.pk,{'kind':'work','intent':'hire','title':'Черновик вакансии UX','description':'Синтетическое описание','capacity':1},draft=True)
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                owner=browser.new_context(viewport={'width':390,'height':844})
                worker=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=owner.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_employer')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.goto(self.live_server_url+'/me/?domain=work#vacancies')
                    card=page.locator(f'#vacancy-{draft.pk}')
                    expect(card.get_by_text('Черновик',exact=True)).to_be_visible()
                    viewer=worker.new_page()
                    viewer.goto(self.live_server_url+'/login/')
                    viewer.locator('#id_username').fill('demo_specialist')
                    viewer.locator('#id_password').fill(creds['password'])
                    viewer.get_by_role('button',name='Войти',exact=True).click()
                    expect(viewer.locator('.identity')).to_have_text('demo_specialist')
                    detail=self.live_server_url+f'/listings/{draft.pk}/'
                    self.assertEqual(viewer.request.get(detail).status,404)
                    card.get_by_role('button',name='Опубликовать черновик',exact=True).click()
                    expected=self.live_server_url+f'/me/?domain=work&vacancies=1#vacancy-{draft.pk}'
                    expect(page).to_have_url(expected)
                    expect(card.get_by_text('Активна',exact=True)).to_be_visible()
                    self.assertEqual(viewer.request.get(detail).status,200)
                    card.get_by_text('Управление вакансией',exact=True).click()
                    card.get_by_role('button',name='Продлить вакансию').click()
                    expect(page).to_have_url(expected)
                    expect(card.locator('input[name=revision]').first).to_have_value('2')
                    expect(card.locator('details.vacancy-lifecycle')).not_to_have_attribute('open','')
                    expect(card.get_by_text('Управление вакансией',exact=True)).to_be_visible()
                    card.get_by_text('Управление вакансией',exact=True).click()
                    card.get_by_text('Архивировать вакансию',exact=True).click()
                    expect(card.get_by_text('Вакансия исчезнет с рынка.',exact=False)).to_be_visible()
                    page.screenshot(path=str(output/'vacancy-lifecycle-mobile.png'),full_page=True)
                    card.get_by_role('button',name='В архив',exact=True).click()
                    expect(card.get_by_text('В архиве',exact=True)).to_be_visible()
                    self.assertEqual(viewer.request.get(detail).status,404)
                    card.get_by_role('button',name='Возобновить вакансию').click()
                    expect(card.get_by_text('Активна',exact=True)).to_be_visible()
                    self.assertEqual(viewer.request.get(detail).status,200)
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                finally: owner.close();worker.close()
            finally: browser.close()
        draft.refresh_from_db()
        self.assertEqual(draft.status,'active')
        self.assertEqual(draft.revision,4)
        print('VACANCY_LIFECYCLE_BROWSER_PASS',flush=True)

    def test_jobseeker_flow(self):
        from playwright.sync_api import expect
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.locator('nav.bottom').get_by_role('link',name='Работа',exact=True).click()
                    tabs=page.locator('[aria-label="Вакансии и поиск работы"]')
                    tabs.get_by_role('link',name='Вакансии',exact=True).click()
                    expect(page.get_by_role('heading',name='Вакансии',exact=True)).to_be_visible()
                    expect(page.get_by_role('heading',name='Ищу работу Python-разработчиком (демо)',exact=True)).to_have_count(0)
                    page.get_by_label('Поиск',exact=True).fill('Python')
                    page.get_by_role('button',name='Найти',exact=True).click()
                    expect(page.get_by_role('heading',name='Вакансии',exact=True)).to_be_visible()
                    page.screenshot(path=str(output/'jobseeker-market-mobile.png'),full_page=True)
                    card=page.locator('article').filter(has=page.get_by_role('heading',name='Учебная вакансия 1',exact=True))
                    card.get_by_role('link',name='Подробнее').click()
                    page.get_by_role('button',name='Откликнуться',exact=True).click()
                    expect(page.get_by_text('Отклик отправлен.',exact=True)).to_be_visible()
                    page.get_by_role('link',name='Мои отклики',exact=True).click()
                    expect(page.locator('#outgoing').get_by_text('Учебная вакансия 1',exact=True)).to_be_visible()
                    card=page.locator('#outgoing article').filter(has=page.get_by_role('heading',name='Учебная вакансия 1',exact=True))
                    card.get_by_text('Отозвать отклик',exact=True).click()
                    card.get_by_role('button',name='Подтвердить отзыв').click()
                    expect(card.get_by_text('Отозван',exact=True)).to_be_visible()
                    page.screenshot(path=str(output/'jobseeker-replies-mobile.png'),full_page=True)
                    page.get_by_role('link',name='Разместить объявление о поиске работы').click()
                    expect(page.locator('#id_intent')).to_have_value('seek_job')
                    expect(page.locator('#id_kind')).to_be_hidden()
                    page.get_by_label('Желаемая должность').fill('Синтетический поиск работы')
                    page.get_by_label('О себе и желаемой работе').fill('Опыт и условия работы')
                    page.get_by_label('Мои навыки через запятую').fill('Python')
                    page.screenshot(path=str(output/'jobseeker-create-mobile.png'),full_page=True)
                    page.get_by_role('button',name='Сохранить и опубликовать').click()
                    expect(page.get_by_role('heading',name='Синтетический поиск работы')).to_be_visible()
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                finally: ctx.close()
            finally: browser.close()
        self.assertEqual(Listing.objects.get(title='Синтетический поиск работы').intent,'seek_job')
        print('JOBSEEKER_FLOW_PASS',flush=True)

    def test_work_market_compact(self):
        from playwright.sync_api import expect
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_specialist')
                    for width in (320,360,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        for side in ('all','offer','demand'):
                            page.goto(self.live_server_url+'/?kind=work&side='+side)
                            data=page.evaluate(MEASURE)
                            self.assertFalse(data['overflow'],(width,side,data))
                            self.assertIsNotNone(data['result_y'])
                            if width==390: self.assertLessEqual(data['result_y'],650,(width,side,data))
                            menu=page.locator('.market-directions')
                            expect(menu).not_to_have_attribute('open','')
                            for label in ('Создать резюме','Создать вакансию'):
                                target=page.get_by_role('link',name=label,exact=True)
                                expect(target).to_be_visible()
                                self.assertGreaterEqual(target.bounding_box()['height'],44)
                            tabs=page.locator('.work-side-tabs')
                            expect(tabs.locator('[aria-current=page]')).to_have_count(1)
                            for target in tabs.locator('a').all(): self.assertGreaterEqual(target.bounding_box()['height'],44)
                            summary=menu.locator('summary')
                            self.assertGreaterEqual(summary.bounding_box()['height'],44)
                            summary.press('Enter')
                            expect(menu.get_by_role('link',name='Фриланс',exact=True)).to_be_visible()
                            self.assertEqual(menu.locator('a:visible').count(),5)
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                            summary.press('Enter')
                            expect(menu.get_by_role('link',name='Фриланс',exact=True)).to_be_hidden()
                            if width==390:
                                page.screenshot(path=str(output/f'compact-work-{side}-390.png'),full_page=True,animations='disabled')
                            print(f'UX_COMPACT_MEASURE width={width} side={side} result_y={data["result_y"]}',flush=True)
                    page.set_viewport_size({'width':390,'height':844})
                    page.goto(self.live_server_url+'/?kind=work&side=offer&q=Python&format=remote')
                    page.locator('.work-side-tabs').get_by_role('link',name='Ищут работу').click()
                    expect(page.locator('#q')).to_have_value('Python')
                    expect(page.locator('#market-format')).to_have_value('remote')
                    page.locator('.market-directions summary').click()
                    page.locator('.market-directions').get_by_role('link',name='Фриланс',exact=True).click()
                    expect(page).to_have_url(self.live_server_url+'/?kind=freelance')
                finally: ctx.close()
            finally: browser.close()
        print('UX_COMPACT_WORK_PASS checks=12',flush=True)

    def test_freelance_flow(self):
        from playwright.sync_api import expect
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                owner=browser.new_context(viewport={'width':390,'height':844})
                worker=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=owner.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_employer')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_employer')
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        for side in ('all','demand','offer'):
                            page.goto(self.live_server_url+'/?kind=freelance&side='+side)
                            data=page.evaluate(MEASURE)
                            self.assertFalse(data['overflow'])
                            if width==390: self.assertLessEqual(data['result_y'],650,data)
                            self.assertEqual(page.locator('.work-side-tabs [aria-current=page]').count(),1)
                    page.set_viewport_size({'width':390,'height':844})
                    page.goto(self.live_server_url+'/?kind=freelance')
                    page.screenshot(path=str(output/'freelance-market-mobile.png'),full_page=True)
                    page.get_by_role('link',name='Ищу исполнителя',exact=True).click()
                    expect(page.get_by_role('heading',name='Создать заказ',exact=True)).to_be_visible()
                    page.get_by_label('Название заказа').fill('Синтетический заказ UX')
                    page.get_by_label('Задача и ожидаемый результат').fill('Сделать макет')
                    page.get_by_role('button',name='Сохранить и опубликовать').click()
                    expect(page.get_by_role('heading',name='Синтетический заказ UX')).to_be_visible()
                    order_url=page.url
                    candidate=worker.new_page()
                    candidate.goto(self.live_server_url+'/login/')
                    candidate.locator('#id_username').fill('demo_specialist')
                    candidate.locator('#id_password').fill(creds['password'])
                    candidate.get_by_role('button',name='Войти',exact=True).click()
                    expect(candidate.locator('.identity')).to_have_text('demo_specialist')
                    candidate.goto(self.live_server_url+'/?kind=freelance')
                    candidate.get_by_role('link',name='Предлагаю услуги',exact=True).click()
                    candidate.get_by_label('Название услуги').fill('Синтетическая услуга UX')
                    candidate.get_by_label('Что я предлагаю и какой результат').fill('Дизайн')
                    candidate.get_by_role('button',name='Сохранить и опубликовать').click()
                    expect(candidate.get_by_role('heading',name='Синтетическая услуга UX')).to_be_visible()
                    candidate.goto(order_url)
                    candidate.get_by_role('button',name='Откликнуться',exact=True).click()
                    candidate.get_by_role('link',name='Мои отклики',exact=True).click()
                    expect(candidate.locator('#outgoing').get_by_text('Синтетический заказ UX',exact=True)).to_be_visible()
                    page.goto(order_url)
                    page.get_by_role('link',name='Смотреть отклики',exact=True).click()
                    expect(page.get_by_role('heading',name='Отклики на заказ')).to_be_visible()
                    scope=page.url
                    self.assertEqual(candidate.request.get(scope).status,404)
                    page.locator('#incoming').get_by_role('button',name='Принять отклик').click()
                    expect(page).to_have_url(scope)
                    expect(page.locator('#agreements').get_by_role('link',name='Открыть договорённость')).to_be_visible()
                    page.screenshot(path=str(output/'freelance-agreement-mobile.png'),full_page=True)
                finally: owner.close();worker.close()
            finally: browser.close()
        self.assertEqual(Listing.objects.get(title='Синтетический заказ UX').intent,'seek_service')
        self.assertEqual(Listing.objects.get(title='Синтетическая услуга UX').intent,'offer_service')
        print('UX_FREELANCE_PASS checks=9',flush=True)

    def test_learning_market_and_group_flow(self):
        from playwright.sync_api import expect
        from django.utils import timezone
        from datetime import timedelta
        from .rules import rules
        from .models import LearningGroup,GroupInterest
        creds=seed()
        today=timezone.localdate()
        minimum=max(2,rules().group_min)
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                owner=browser.new_context(viewport={'width':390,'height':844})
                learner=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=owner.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_teacher')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_teacher')
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        for side in ('all','demand','offer'):
                            page.goto(self.live_server_url+'/?kind=learning&side='+side)
                            data=page.evaluate(MEASURE)
                            self.assertFalse(data['overflow'])
                            if width==390: self.assertLessEqual(data['result_y'],650,data)
                            self.assertEqual(page.locator('.work-side-tabs [aria-current=page]').count(),1)
                    page.set_viewport_size({'width':390,'height':844})
                    page.goto(self.live_server_url+'/?kind=learning')
                    page.screenshot(path=str(output/'learning-market-mobile.png'),full_page=True)
                    page.get_by_role('link',name='Могу научить',exact=True).click()
                    expect(page.locator('#id_intent')).to_have_value('teach')
                    page.get_by_label('Название обучения').fill('Синтетическое обучение UX')
                    page.get_by_label('Программа и результат обучения').fill('Программа курса')
                    page.locator('#id_format').select_option('course')
                    page.get_by_role('button',name='Сохранить и опубликовать').click()
                    expect(page.get_by_role('heading',name='Синтетическое обучение UX')).to_be_visible()
                    page.goto(self.live_server_url+'/?kind=learning')
                    page.get_by_role('link',name='Учебные группы',exact=True).first.click()
                    page.get_by_role('link',name='Предложить группу',exact=True).click()
                    page.get_by_label('Название группы').fill('Синтетическая группа UX')
                    page.get_by_label('Программа и условия участия').fill('Программа группы')
                    page.locator('#id_capacity').fill(str(minimum))
                    page.locator('#id_start_on').fill(today.isoformat())
                    page.locator('#id_end_on').fill((today+timedelta(days=1)).isoformat())
                    page.locator('#id_schedule').fill('18:00 UTC')
                    page.get_by_role('button',name='Сохранить',exact=True).click()
                    expect(page.get_by_role('heading',name='Синтетическая группа UX')).to_be_visible()
                    expect(page.get_by_text(f'До минимального числа участников не хватает: {minimum}.',exact=True)).to_be_visible()
                    expect(page.get_by_role('progressbar',name='Минимум для старта')).to_have_attribute('value','0')
                    expect(page.get_by_role('progressbar',name='Минимум для старта')).to_have_attribute('max',str(minimum))
                    expect(page.get_by_role('progressbar',name='Занято мест')).to_have_attribute('value','0')
                    expect(page.get_by_role('button',name='Начать обучение',exact=True)).to_have_count(0)
                    group_url=page.url
                    candidate=learner.new_page()
                    candidate.goto(self.live_server_url+'/login/')
                    candidate.locator('#id_username').fill('demo_learner_1')
                    candidate.locator('#id_password').fill(creds['password'])
                    candidate.get_by_role('button',name='Войти',exact=True).click()
                    expect(candidate.locator('.identity')).to_have_text('demo_learner_1')
                    candidate.goto(group_url)
                    candidate.get_by_role('button',name='Записаться',exact=True).click()
                    expect(candidate.get_by_text('Записан',exact=True)).to_be_visible()
                    expect(candidate.get_by_role('heading',name='Запись и подтверждение участия')).to_have_count(0)
                    candidate.goto(self.live_server_url+'/learning/groups/?mode=mine')
                    expect(candidate.get_by_role('link',name='Синтетическая группа UX',exact=True)).to_be_visible()
                    page.reload()
                    expect(page.get_by_text('Активных записавшихся: 1.',exact=False)).to_be_visible()
                    expect(page.get_by_text(f'До минимального числа участников не хватает: {minimum-1}.',exact=True)).to_be_visible()
                    expect(page.get_by_role('progressbar',name='Минимум для старта')).to_have_attribute('value','1')
                    expect(page.get_by_role('progressbar',name='Занято мест')).to_have_attribute('value','1')
                    expect(page.get_by_role('button',name='Начать обучение',exact=True)).to_have_count(0)
                    page.screenshot(path=str(output/'learning-organizer-mobile.png'),full_page=True)
                finally: owner.close();learner.close()
            finally: browser.close()
        group=LearningGroup.objects.get(title='Синтетическая группа UX')
        self.assertEqual(GroupInterest.objects.filter(group=group,state='enrolled').count(),1)
        self.assertEqual(Listing.objects.get(title='Синтетическое обучение UX').intent,'teach')
        print('UX_LEARNING_PASS checks=9',flush=True)

    def test_unified_market_and_owner_scope(self):
        from playwright.sync_api import expect
        creds=seed()
        own=Listing.objects.get(title='Ищу работу Python-разработчиком (демо)')
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_specialist')
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        for kind in ('work','freelance','learning'):
                            page.goto(self.live_server_url+'/?kind='+kind)
                            data=page.evaluate(MEASURE)
                            self.assertFalse(data['overflow'],(width,kind,data))
                            if width==390: self.assertLessEqual(data['result_y'],650,data)
                            actions=page.locator('.market-primary-actions a')
                            self.assertEqual(actions.count(),2)
                            tools=page.locator('.market-tools')
                            expect(tools.get_by_role('link',name='Мои отклики',exact=True,include_hidden=True)).to_be_hidden()
                            tools.locator('summary').click()
                            expect(tools.get_by_role('link',name='Мои отклики',exact=True)).to_be_visible()
                            expect(tools.get_by_role('link',name='Мои объявления',exact=True)).to_be_visible()
                            tools.locator('summary').click()
                            for action in actions.all():
                                self.assertGreaterEqual(action.bounding_box()['height'],44)
                            if width==390:
                                page.screenshot(path=str(output/f'unified-{kind}-mobile.png'),full_page=True)
                            print(f'UX_UNIFIED_MEASURE width={width} kind={kind} result_y={data["result_y"]}',flush=True)
                    page.goto(self.live_server_url+f'/listings/{own.pk}/')
                    page.get_by_role('link',name='Смотреть отклики').click()
                    expect(page.get_by_role('heading',name='Отклики на объявление')).to_be_visible()
                    expect(page).to_have_url(self.live_server_url+f'/me/?domain=work&publication={own.pk}#incoming')
                finally: ctx.close()
            finally: browser.close()
        print('UX_UNIFIED_PASS checks=9',flush=True)

    def test_core_market_end_to_end(self):
        from playwright.sync_api import expect
        from urllib.parse import urlencode
        from .models import Profile,Application,Agreement,CandidateInvitation,Review,Notification,ApplicationMessage,Message
        from concurrent.futures import ThreadPoolExecutor
        from django.db import connections
        from urllib.parse import parse_qs

        def notice_state(model,body,prefix):
            # Playwright's sync facade still runs an asyncio loop on this thread.
            # Read committed LiveServerTestCase state via a separate DB connection.
            def read():
                try:
                    message_id=model.objects.values_list('pk',flat=True).get(body=body)
                    read_at=Notification.objects.values_list('read_at',flat=True).get(key=f'{prefix}:{message_id}')
                    return message_id,read_at
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(read).result()

        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            a=browser.new_context(viewport={'width':390,'height':844})
            b=browser.new_context(viewport={'width':390,'height':844})
            try:
                owner=a.new_page();candidate=b.new_page()
                for page,username in [(owner,'demo_employer'),(candidate,'demo_specialist')]:
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill(username)
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text(username)
                    page.locator('.profile-entry').click()
                    expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                # Legacy full editor remains supported; wizard has its own regression.
                candidate.goto(self.live_server_url+'/me/profile/')
                candidate.locator('#id_display_name').fill('Синтетический кандидат UX')
                candidate.locator('#id_headline').fill('Инженер автоматизации')
                candidate.locator('#id_education').fill('Учебный пример образования')
                candidate.locator('#id_portfolio').fill('Учебный пример портфолио')
                candidate.locator('#id_work_format').select_option('remote')
                candidate.locator('#id_discoverable').check()
                candidate.locator('#id_contact_opt_in').check()
                candidate.get_by_role('button',name='Сохранить',exact=True).click()
                expect(candidate.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                expect(candidate.get_by_text('Учебный пример образования',exact=True)).to_be_visible()
                candidate.screenshot(path=str(output/'core-profile-mobile.png'),full_page=True)
                candidate.get_by_role('link',name='Предпросмотр профиля').click()
                expect(candidate.get_by_role('heading',name='Синтетический кандидат UX')).to_be_visible()
                profile_url=candidate.url
                owner.get_by_role('link',name='Настроить карточку компании').click()
                owner.locator('#id_employer_name').fill('Синтетическая компания UX')
                owner.locator('#id_employer_about').fill('Учебное описание компании')
                owner.locator('#id_discoverable').check()
                owner.get_by_role('button',name='Сохранить',exact=True).click()
                expect(owner.get_by_role('heading',name='Синтетическая компания UX')).to_be_visible()
                company_url=owner.url
                owner.get_by_role('link',name='Создать вакансию',exact=True).click()
                expect(owner.locator('#id_company_name')).to_have_value('Синтетическая компания UX')
                owner.locator('#id_title').fill('Синтетическая вакансия UX')
                owner.locator('#id_description').fill('Синтетические условия сотрудничества')
                owner.get_by_role('button',name='Предпросмотр вакансии').click()
                expect(owner.get_by_role('heading',name='Предпросмотр вакансии')).to_be_visible()
                expect(owner.get_by_text('Синтетическая компания UX · указано автором',exact=True)).to_be_visible()
                owner.get_by_role('button',name='Опубликовать вакансию').click()
                expect(owner.get_by_role('heading',name='Синтетическая вакансия UX')).to_be_visible()
                listing_url=owner.url
                candidate.goto(listing_url)
                expect(candidate.get_by_text('Отклики: 0',exact=True)).to_be_visible()
                candidate.get_by_role('link',name='Синтетическая компания UX',exact=True).click()
                expect(candidate).to_have_url(company_url)
                expect(candidate.get_by_role('link',name='Синтетическая вакансия UX')).to_be_visible()
                candidate.screenshot(path=str(output/'core-company-mobile.png'),full_page=True)
                owner.goto(self.live_server_url+'/?'+urlencode({'kind':'people','q':'автоматизации'}))
                owner.get_by_role('link',name='Синтетический кандидат UX',exact=True).click()
                expect(owner).to_have_url(profile_url)
                expect(owner.get_by_text('Учебный пример портфолио',exact=True)).to_be_visible()
                owner.get_by_role('link',name='Пригласить на вакансию').click()
                owner.locator('#vacancy').select_option(label='Синтетическая вакансия UX')
                owner.get_by_role('button',name='Пригласить',exact=True).click()
                expect(owner.get_by_text('Ожидает ответа',exact=True)).to_be_visible()
                owner.screenshot(path=str(output/'core-invitation-mobile.png'),full_page=True)
                candidate.goto(self.live_server_url+'/inbox/')
                candidate.get_by_role('button',name='Открыть приглашения на вакансии').click()
                candidate.get_by_role('button',name='Откликнуться',exact=True).click()
                expect(candidate.get_by_text('Кандидат согласился откликнуться',exact=True)).to_be_visible()
                owner.goto(listing_url)
                expect(owner.get_by_text('Отклики: 1',exact=True)).to_be_visible()
                owner.get_by_role('link',name='Смотреть отклики',exact=True).click()
                expect(owner.get_by_role('heading',name='Подбор кандидатов')).to_be_visible()
                scope=owner.url
                owner.locator('#incoming').get_by_role('link',name='Обсудить отклик',exact=True).click()
                expect(owner.get_by_role('heading',name='Обсуждение отклика')).to_be_visible()
                chat_url=owner.url
                owner.locator('#id_body').fill('Синтетическое собеседование: удобно завтра в 15:00?')
                owner.get_by_role('button',name='Отправить',exact=True).click()
                expect(owner.get_by_text('Синтетическое собеседование: удобно завтра в 15:00?',exact=True)).to_be_visible()
                candidate.goto(self.live_server_url+'/inbox/')
                candidate.get_by_role('button',name='Открыть обсуждение отклика',exact=True).click()
                expect(candidate).to_have_url(chat_url)
                candidate.locator('#id_body').fill('Да, удобно.')
                candidate.get_by_role('button',name='Отправить',exact=True).click()
                expect(candidate.get_by_text('Да, удобно.',exact=True)).to_be_visible()
                message_id,read_at=notice_state(ApplicationMessage,'Да, удобно.','application-message')
                self.assertIsNone(read_at)
                owner.bring_to_front()
                with owner.expect_response(lambda response:'/inbox/chat/' in response.url and response.request.method=='POST' and str(message_id) in parse_qs(response.request.post_data or '').get('early',[])) as acknowledgement:
                    owner.reload()
                    owner.get_by_text('Да, удобно.',exact=True).scroll_into_view_if_needed()
                self.assertEqual(acknowledgement.value.status,200)
                self.assertIn('application/x-www-form-urlencoded',acknowledgement.value.request.headers.get('content-type',''))
                self.assertIsNotNone(notice_state(ApplicationMessage,'Да, удобно.','application-message')[1])
                unread=acknowledgement.value.json()['unread']
                if unread:
                    expect(owner.locator('.inbox-entry .inbox-count')).to_have_text('99+' if unread>=100 else str(unread))
                else:
                    expect(owner.locator('.inbox-entry .inbox-count')).to_have_count(0)
                expect(owner).to_have_title('Обсуждение отклика — AM HH')
                expect(owner.get_by_text('Да, удобно.',exact=True)).to_be_visible()
                for width in (320,390,1440):
                    owner.set_viewport_size({'width':width,'height':844})
                    self.assertFalse(owner.evaluate(MEASURE)['overflow'],(chat_url,width))
                owner.set_viewport_size({'width':390,'height':844})
                owner.screenshot(path=str(output/'release-negotiation-mobile.png'),full_page=True)
                owner.goto(scope)
                owner.get_by_text('Этап: Новый',exact=True).click()
                owner.locator('select[name=stage]').select_option('interview')
                owner.get_by_role('button',name='Сохранить этап').click()
                expect(owner.get_by_text('Этап: Собеседование',exact=True)).to_be_visible()
                scope=owner.url
                candidate.goto(scope)
                self.assertEqual(candidate.request.get(scope).status,404)
                owner.screenshot(path=str(output/'core-hiring-mobile.png'),full_page=True)
                for page,url in [(owner,scope),(candidate,company_url),(candidate,profile_url),(owner,self.live_server_url+'/me/professional/')]:
                    page.goto(url)
                    for width in (320,390,1440):
                        page.set_viewport_size({'width':width,'height':844})
                        self.assertFalse(page.evaluate(MEASURE)['overflow'],(url,width))
                owner.goto(scope)
                owner.get_by_role('button',name='Принять отклик',exact=True).click()
                owner.locator('#agreements').get_by_role('link',name='Открыть договорённость').click()
                agreement_url=owner.url
                owner.get_by_role('link',name='Обсуждение до принятия отклика',exact=True).click()
                expect(owner).to_have_url(chat_url)
                expect(owner.get_by_text('Да, удобно.',exact=True)).to_be_visible()
                expect(owner.get_by_role('button',name='Отправить',exact=True)).to_have_count(0)
                owner.get_by_role('link',name='Перейти к договорённости').click()
                expect(owner).to_have_url(agreement_url)
                owner.locator('.chat-composer textarea').fill('Синтетическое сообщение после принятия')
                owner.locator('.chat-composer').get_by_role('button',name='Отправить').click()
                expect(owner.get_by_text('Синтетическое сообщение после принятия',exact=True)).to_be_visible()
                message_id,read_at=notice_state(Message,'Синтетическое сообщение после принятия','message')
                self.assertIsNone(read_at)
                candidate.bring_to_front()
                with candidate.expect_response(lambda response:'/inbox/chat/' in response.url and response.request.method=='POST' and str(message_id) in parse_qs(response.request.post_data or '').get('later',[])) as acknowledgement:
                    candidate.goto(agreement_url)
                    candidate.get_by_text('Синтетическое сообщение после принятия',exact=True).scroll_into_view_if_needed()
                self.assertEqual(acknowledgement.value.status,200)
                self.assertIsNotNone(notice_state(Message,'Синтетическое сообщение после принятия','message')[1])
                expect(candidate.get_by_text('Да, удобно.',exact=True)).to_be_visible()
                owner.bring_to_front()
                print('RELEASE_NEGOTIATION_BROWSER_PASS layouts=3 read_early=1 read_later=1',flush=True)
                owner.get_by_role('button',name='Подтвердить найм').click()
                candidate.goto(agreement_url)
                candidate.get_by_role('button',name='Подтвердить выход на работу').click()
                candidate.locator('#id_review_score').select_option('5')
                candidate.locator('#id_review_body').fill('PRIVATE-SYNTHETIC-CORE')
                expect(candidate.locator('#id_review_aggregate_consent')).not_to_be_checked()
                candidate.locator('#id_review_aggregate_consent').check()
                candidate.get_by_role('button',name='Оставить отзыв').click()
                expect(candidate.get_by_role('button',name='Отозвать согласие')).to_be_visible()
                owner.goto(agreement_url)
                expect(owner.get_by_text('PRIVATE-SYNTHETIC-CORE',exact=True)).to_have_count(0)
                owner.locator('#id_review_score').select_option('4')
                owner.get_by_role('button',name='Оставить отзыв').click()
                expect(owner.get_by_text('PRIVATE-SYNTHETIC-CORE',exact=True)).to_be_visible()
                candidate.reload()
                candidate.get_by_role('button',name='Отозвать согласие').click()
                expect(candidate.get_by_role('button',name='Разрешить учёт оценки в рейтинге')).to_be_visible()
            finally:
                a.close();b.close();browser.close()
        listing=Listing.objects.get(title='Синтетическая вакансия UX')
        self.assertEqual(CandidateInvitation.objects.get(listing=listing).status,'accepted')
        app=Application.objects.get(listing=listing)
        self.assertEqual(app.hiring_stage,'interview')
        agreement=Agreement.objects.get(application=app)
        self.assertEqual(agreement.status,'completed')
        self.assertFalse(Review.objects.get(agreement=agreement,author_id=app.member_id).aggregate_consent)
        print('CORE_MARKET_BROWSER_PASS layouts=12',flush=True)

    def test_release_personal_navigation(self):
        from playwright.sync_api import expect
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_employer')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    expect(page.locator('.identity')).to_have_text('demo_employer')
                    checks=0
                    for width in (320,390,768,1024,1440):
                        page.set_viewport_size({'width':width,'height':900})
                        page.goto(self.live_server_url+'/for-you/')
                        nav=page.locator('nav.bottom' if width<=720 else 'nav.nav')
                        for label,kind in [('Работа','work'),('Фриланс','freelance'),('Обучение','learning')]:
                            nav.get_by_role('link',name=label,exact=True).click()
                            expect(page).to_have_url(self.live_server_url+'/?kind='+kind)
                            expect(nav.get_by_role('link',name=label,exact=True)).to_have_attribute('aria-current','page')
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                            checks+=1
                        nav.get_by_role('link',name='Отклики',exact=True).click()
                        expect(page.get_by_role('heading',name='Отклики',exact=True)).to_be_visible()
                        expect(page.locator('#incoming')).to_be_visible()
                        expect(page.locator('#publications')).to_have_count(0)
                        page.get_by_role('link',name='Отправленные',exact=True).click()
                        expect(page.locator('#outgoing')).to_be_visible()
                        expect(page.locator('#incoming')).to_have_count(0)
                        page.get_by_role('link',name='Приглашения',exact=True).click()
                        expect(page.get_by_role('heading',name='Приглашения на вакансии')).to_be_visible()
                        page.locator('.message-entry').click()
                        expect(page.get_by_role('heading',name='Сообщения',exact=True)).to_be_visible()
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        page.locator('.account-menu > summary').click()
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        page.locator('.account-panel').get_by_role('link',name='Мои объявления',exact=True).click()
                        expect(page.get_by_role('heading',name='Мои объявления',exact=True)).to_be_visible()
                        expect(page.locator('#vacancies')).to_be_visible()
                        expect(page.locator('#incoming')).to_have_count(0)
                        page.locator('.account-menu > summary').click()
                        page.locator('.account-panel').get_by_role('link',name='Сотрудничество',exact=True).click()
                        expect(page.get_by_role('heading',name='Сотрудничество',exact=True).first).to_be_visible()
                        expect(page.locator('#agreements')).to_be_visible()
                        expect(page.locator('#publications')).to_have_count(0)
                        page.locator('.profile-entry').click()
                        expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        if width in (390,1440):
                            page.screenshot(path=str(output/f'release-profile-{width}.png'),full_page=True)
                        checks+=6
                    print(f'UX_RELEASE_NAV_PASS checks={checks}',flush=True)
                finally: ctx.close()
            finally: browser.close()

    def test_release_resume_builder(self):
        from playwright.sync_api import expect
        from .models import Profile,ResumeDraft
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        original=Profile.objects.get(member__user__username='demo_specialist')
        old=original.headline
        profile_url=self.live_server_url+f'/profiles/{original.pk}/'
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.locator('.profile-entry').click()
                    page.get_by_role('link',name='Редактировать резюме',exact=True).click()
                    expect(page.get_by_text('Шаг 1 из 5',exact=False)).to_be_visible()
                    page.locator('#id_headline').fill('Синтетическое резюме конструктора')
                    page.locator('#id_work_format').select_option('hybrid')
                    page.locator('#id_region').fill('')
                    page.get_by_role('button',name='Далее',exact=True).click()
                    self.assertFalse(page.locator('#id_region').evaluate('(e)=>e.validity.valid'))
                    page.locator('#id_region').fill('Учебный город')
                    page.get_by_role('button',name='Далее',exact=True).click()
                    expect(page.get_by_text('Шаг 2 из 5',exact=False)).to_be_visible()
                    page.locator('#id_experience-0-company').fill('Учебная компания')
                    page.locator('#id_experience-0-position').fill('Инженер')
                    page.locator('#id_experience-0-start').fill('2020-01')
                    page.locator('#id_experience-0-current').check()
                    page.get_by_role('button',name='Сохранить и добавить ещё',exact=True).click()
                    expect(page.locator('#id_experience-1-company')).to_be_visible()
                    page.locator('#id_experience-1-company').fill('Другая учебная компания')
                    page.locator('#id_experience-1-position').fill('Стажёр')
                    page.locator('#id_experience-1-start').fill('2019-01')
                    page.locator('#id_experience-1-end').fill('2019-12')
                    page.get_by_role('button',name='Сохранить и выйти',exact=True).click()
                    expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                    public_version=page.request.get(profile_url)
                    self.assertEqual(public_version.status,200)
                    self.assertIn(old,public_version.text())
                    self.assertNotIn('Синтетическое резюме конструктора',public_version.text())
                    page.locator('.account-menu > summary').click()
                    page.get_by_role('button',name='Выйти',exact=True).click()
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.locator('.profile-entry').click()
                    page.get_by_role('link',name='Редактировать резюме',exact=True).click()
                    expect(page.get_by_text('Шаг 2 из 5',exact=False)).to_be_visible()
                    expect(page.locator('#id_experience-1-company')).to_have_value('Другая учебная компания')
                    page.locator('#id_experience-1-DELETE').check()
                    page.get_by_role('button',name='Далее',exact=True).click()
                    expect(page.get_by_text('Шаг 3 из 5',exact=False)).to_be_visible()
                    page.locator('#id_education-0-institution').fill('Учебное заведение')
                    page.locator('#id_education-0-specialty').fill('Инженерия')
                    page.locator('#id_education-0-year').fill('2019')
                    page.get_by_role('button',name='Далее',exact=True).click()
                    page.locator('#id_skills').fill('Python, Django')
                    page.locator('#id_projects-0-title').fill('Учебный проект')
                    page.locator('#id_projects-0-url').fill('https://example.org/project')
                    page.get_by_role('button',name='Далее',exact=True).click()
                    expect(page.get_by_text('Шаг 5 из 5',exact=False)).to_be_visible()
                    expect(page.get_by_role('link',name='Смотреть работу (внешняя ссылка)')).to_have_attribute('href','https://example.org/project')
                    page.locator('#id_discoverable').check()
                    public_version=page.request.get(profile_url)
                    self.assertEqual(public_version.status,200)
                    self.assertIn(old,public_version.text())
                    self.assertNotIn('Синтетическое резюме конструктора',public_version.text())
                    for width in (320,390,768,1024,1440):
                        page.set_viewport_size({'width':width,'height':900})
                        self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        if width in (390,1440): page.screenshot(path=str(output/f'resume-preview-{width}.png'),full_page=True)
                    page.get_by_role('button',name='Сохранить резюме',exact=True).click()
                    expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                    page.get_by_role('link',name='Редактировать резюме',exact=True).click()
                    expect(page.get_by_text('Шаг 1 из 5',exact=False)).to_be_visible()
                    expect(page.locator('#id_region')).to_have_attribute('list','city-suggestions')
                    self.assertEqual(page.locator('#city-suggestions option[value="Ростов-на-Дону"]').count(),1)
                    page.locator('#id_region').fill('Ростов-на-Дону')
                    page.get_by_role('button',name='Сохранить и к предпросмотру',exact=True).click()
                    expect(page.get_by_text('Шаг 5 из 5',exact=False)).to_be_visible()
                    expect(page.get_by_role('link',name='Смотреть работу (внешняя ссылка)')).to_have_attribute('href','https://example.org/project')
                    expect(page.locator('#id_discoverable')).to_be_checked()
                    page.get_by_role('button',name='Сохранить резюме',exact=True).click()
                    expect(page.get_by_role('heading',name='Мой профиль',exact=True)).to_be_visible()
                finally: ctx.close()
            finally: browser.close()
        p=Profile.objects.get(member__user__username='demo_specialist')
        self.assertEqual(p.headline,'Синтетическое резюме конструктора')
        self.assertEqual(len(p.resume_experience),1)
        self.assertEqual(len(p.resume_education),1)
        self.assertEqual(len(p.resume_projects),1)
        self.assertFalse(ResumeDraft.objects.filter(member=p.member).exists())
        self.assertEqual(p.region,'Ростов-на-Дону')
        print('UX_RELEASE_RESUME_PASS steps=5 quick_steps=2 layouts=5',flush=True)

    def test_release_avatar_upload(self):
        from playwright.sync_api import expect
        from base64 import urlsafe_b64encode
        from .avatars import encode_pixels,SIZE
        from .models import Avatar,Profile
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        png=encode_pixels(urlsafe_b64encode(bytes([20,120,180])*(SIZE*SIZE)).decode())
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    page.locator('.profile-entry').click()
                    page.get_by_role('link',name='Изменить фотографию',exact=True).click()
                    expect(page.get_by_role('heading',name='Фотография профиля')).to_be_visible()
                    page.locator('#avatar-file').set_input_files({'name':'test.svg','mimeType':'image/svg+xml','buffer':b'<svg xmlns="http://www.w3.org/2000/svg"/>'})
                    expect(page.locator('#avatar-status')).to_contain_text('Не удалось прочитать')
                    expect(page.locator('#avatar-save')).to_be_disabled()
                    page.locator('#avatar-file').set_input_files({'name':'synthetic.png','mimeType':'image/png','buffer':png})
                    expect(page.locator('#avatar-save')).to_be_enabled()
                    expect(page.locator('#avatar-preview')).to_be_visible()
                    self.assertEqual(len(page.locator('#avatar-pixels').input_value()),57600)
                    page.locator('#avatar-save').click()
                    expect(page.get_by_alt_text('Текущее изображение')).to_be_visible()
                    expect(page.locator('.avatar-header')).to_be_visible()
                    self.assertTrue(page.get_by_alt_text('Текущее изображение').evaluate('(img)=>img.complete && img.naturalWidth===120'))
                    self.assertFalse(page.evaluate(MEASURE)['overflow'])
                    page.screenshot(path=str(output/'release-avatar-mobile.png'),full_page=True)
                    saved=page.request.get(self.live_server_url+'/me/avatar/person/image/')
                    self.assertEqual(saved.status,200)
                    self.assertTrue(saved.body().startswith(b'\x89PNG\r\n\x1a\n'))
                    page.get_by_role('button',name='Удалить фотографию',exact=True).click()
                    expect(page.get_by_alt_text('Текущее изображение')).to_have_count(0)
                    self.assertEqual(page.request.get(self.live_server_url+'/me/avatar/person/image/').status,404)
                    print('UX_RELEASE_AVATAR_PASS upload=1 reject=1 delete=1',flush=True)
                finally: ctx.close()
            finally: browser.close()

    def test_release_market_directories(self):
        from playwright.sync_api import expect
        creds=seed()
        output=Path('ux-audit-evidence')
        output.mkdir(exist_ok=True)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':390,'height':844})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_specialist')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    for market,heading,tab,directory in [('Работа','Вакансии','Кандидаты','candidates'),('Фриланс','Заказы','Исполнители','providers'),('Обучение','Предложения обучения','Преподаватели','teachers')]:
                        page.goto(self.live_server_url+'/for-you/')
                        page.locator('nav.bottom').get_by_role('link',name=market,exact=True).click()
                        expect(page.get_by_role('heading',name=heading,exact=True)).to_be_visible()
                        page.locator('.work-side-tabs').get_by_role('link',name=tab,exact=True).click()
                        expect(page).to_have_url(self.live_server_url+'/?kind='+directory)
                        expect(page.get_by_role('heading',name=tab,exact=True)).to_be_visible()
                        expect(page.locator('nav.bottom').get_by_role('link',name=market,exact=True)).to_have_attribute('aria-current','page')
                        expect(page.locator('.work-side-tabs [aria-current=page]')).to_have_count(1)
                        for width in (320,390,1440):
                            page.set_viewport_size({'width':width,'height':844})
                            self.assertFalse(page.evaluate(MEASURE)['overflow'],(directory,width))
                        page.set_viewport_size({'width':390,'height':844})
                        page.screenshot(path=str(output/f'release-directory-{directory}.png'),full_page=True)
                        page.get_by_label('Поиск',exact=True).fill('Python')
                        page.get_by_role('button',name='Найти',exact=True).click()
                        expect(page.get_by_role('heading',name=tab,exact=True)).to_be_visible()
                        expect(page.locator('form.search input[name=kind]')).to_have_value(directory)
                        expect(page.locator('.market-tools input[name=kind]')).to_have_value(directory)
                    print('UX_RELEASE_DIRECTORIES_PASS markets=3 layouts=9',flush=True)
                finally: ctx.close()
            finally: browser.close()


    def test_interests_discoverability(self):
        from playwright.sync_api import expect
        from urllib.parse import urlencode
        creds=seed()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for javascript in (True,False):
                    ctx=browser.new_context(viewport={'width':390,'height':844},java_script_enabled=javascript)
                    try:
                        page=ctx.new_page()
                        page.goto(self.live_server_url+'/login/')
                        page.locator('#id_username').fill('demo_specialist')
                        page.locator('#id_password').fill(creds['password'])
                        page.get_by_role('button',name='Войти',exact=True).click()
                        for kind,side,fmt,intent in [('work','offer','remote','hire'),('freelance','demand','remote','seek_service'),('learning','offer','course','teach')]:
                            url=self.live_server_url+'/?'+urlencode({'kind':kind,'side':side,'format':fmt,'q':'Python'})
                            for width in (320,390,1440):
                                page.set_viewport_size({'width':width,'height':844})
                                page.goto(url)
                                link=page.get_by_role('link',name='Получать уведомления',exact=True)
                                expect(link).to_be_visible()
                                link.click()
                                expect(page.get_by_role('heading',name='Мои интересы',exact=True)).to_be_visible()
                                expect(page.locator('input[name=intent][value='+intent+']')).to_be_checked()
                                expect(page.locator('input[name=intent]:checked')).to_have_count(1)
                                expect(page.locator('#id_skill')).to_have_value('Python')
                                expect(page.locator('#id_fmt')).to_have_value(fmt)
                                if javascript:
                                    expect(page.locator('#interest-preview')).to_contain_text('Python')
                                expect(page.get_by_text('Бесплатные уведомления только внутри AM HH',exact=False)).to_be_visible()
                                self.assertFalse(page.evaluate(MEASURE)['overflow'])
                        page.goto(self.live_server_url+'/for-you/')
                        page.locator('a.inbox-entry').click()
                        expect(page.get_by_role('heading',name='Уведомления',exact=True)).to_be_visible()
                        page.get_by_role('link',name='Настроить уведомления',exact=True).click()
                        expect(page.get_by_role('heading',name='Мои интересы',exact=True)).to_be_visible()
                        expect(page.locator('details.interest-format summary')).to_be_visible()
                        expect(page.locator('#id_fmt')).to_be_hidden()
                        page.locator('input[name=intent][value=hire]').check()
                        page.locator('input[name=intent][value=teach]').check()
                        page.locator('#id_skill').fill('Synthetic multi browser topic')
                        if javascript:
                            expect(page.locator('#id_fmt option[value=remote]')).to_be_disabled()
                            expect(page.locator('#id_fmt option[value=course]')).to_be_disabled()
                            expect(page.locator('#interest-preview')).to_contain_text('Новые вакансии; Предложения обучения')
                        expect(page.locator('#id_fmt')).to_have_value('unspecified')
                        page.get_by_role('button',name='Включить уведомления').click()
                        expect(page.get_by_text('Уведомления по выбранным интересам включены.',exact=True)).to_be_visible()
                        expect(page.get_by_role('heading',name='Новые вакансии · synthetic multi browser topic')).to_be_visible()
                        expect(page.get_by_role('heading',name='Предложения обучения · synthetic multi browser topic')).to_be_visible()
                        page.goto(self.live_server_url+'/for-you/')
                        expect(page.locator('main').get_by_role('link',name='Мои интересы',exact=True).first).to_be_visible()
                        page.locator('main').get_by_role('link',name='Мои интересы',exact=True).first.click()
                        expect(page.get_by_role('heading',name='Мои интересы',exact=True)).to_be_visible()
                    finally: ctx.close()
            finally: browser.close()
        print('SUB_INTERESTS_BROWSER_PASS markets=3 widths=3 javascript_modes=2',flush=True)


    def test_short_pages_start_at_top(self):
        from playwright.sync_api import expect
        creds=seed()
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                ctx=browser.new_context(viewport={'width':1440,'height':1000})
                try:
                    page=ctx.new_page()
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill('demo_admin')
                    page.locator('#id_password').fill(creds['password'])
                    page.get_by_role('button',name='Войти',exact=True).click()
                    for width,height in ((1440,1000),(1100,1100),(390,844),(320,900)):
                        page.set_viewport_size({'width':width,'height':height})
                        for route in ('/messages/','/inbox/','/more/','/subscriptions/'):
                            self.assertEqual(page.goto(self.live_server_url+route).status,200)
                            expect(page.locator('header.top')).to_be_visible()
                            y=page.locator('header.top').bounding_box()['y']
                            self.assertLessEqual(y,32,(route,width,height,y))
                            self.assertFalse(page.evaluate(MEASURE)['overflow'])
                finally: ctx.close()
            finally: browser.close()
        print('UAT_LAYOUT_TOP_PASS routes=4 viewports=4',flush=True)
