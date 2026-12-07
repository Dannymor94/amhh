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
 const first=[...main.querySelectorAll('h2')].find(e=>e.textContent.trim()==='Объявления');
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
                        page.goto(self.live_server_url+'/?kind=learning')
                        page.locator('.advanced-filters summary').first.click()
                        self.assertEqual(page.locator('#market-format option').evaluate_all('(es)=>es.map(e=>e.value)'),['all','course','mentoring','unspecified'])
                        for name,navlabel,selector in [('create_job','Работа','a[href$="intent=seek_job"]'),('create_learning','Обучение','a[href$="intent=seek_learning"]'),('profile','Ещё','a[href="/me/profile/"]'),('groups','Обучение','a[href="/learning/groups/"]')]:
                            page.goto(self.live_server_url+'/for-you/')
                            page.locator('nav.nav').get_by_role('link',name=navlabel,exact=True).click()
                            page.locator('main').locator(selector).first.click()
                            expected={'create_job':'/listings/new/?intent=seek_job','create_learning':'/listings/new/?intent=seek_learning','profile':'/me/profile/','groups':'/learning/groups/'}[name]
                            self.assertEqual(page.url.split(self.live_server_url)[-1],expected)
                            clicks.append({'user':user,'task':name,'clicks':2,'end':expected})
                        page.goto(self.live_server_url+'/for-you/')
                        page.locator('nav.nav').get_by_role('link',name='Мои дела',exact=True).click()
                        clicks.append({'user':user,'task':'workspace','clicks':1,'end':page.url.split(self.live_server_url)[-1]})
                    finally: ctx.close()
            finally: browser.close()
        (output/'measurements.json').write_text(json.dumps({'measurements':measurements,'clicks':clicks},ensure_ascii=False,indent=2),encoding='utf-8')
        for c in clicks: print('UX_CLICKS '+json.dumps(c,ensure_ascii=False),flush=True)
        print(f'UX_AUDIT_COMPLETE measurements={len(measurements)} click_paths={len(clicks)}',flush=True)
