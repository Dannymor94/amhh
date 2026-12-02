"""Actual browser probe, explicit CI invocation, synthetic sessions only."""
from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase, Client
from playwright.sync_api import sync_playwright, expect
from .models import Member, Listing, Application, Agreement, Message, Initiative, SupportTicket

class BrowserProbe(LiveServerTestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_browser_owner'))
        self.worker=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_browser_worker'))
    def session_cookie(self,member):
        c=Client()
        c.force_login(member.user)
        return c.cookies['sessionid'].value
    def session(self,browser,cookie):
        context=browser.new_context(viewport={'width':390,'height':844})
        context.add_cookies([{'name':'sessionid','value':cookie,'url':self.live_server_url}])
        return context
    def layout(self,page,widths):
        for width in widths:
            page.set_viewport_size({'width':width,'height':900})
            expect(page.locator('main')).to_be_visible()
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),
                f'horizontal overflow at {width}px on {page.url}')
            print(f'BROWSER_LAYOUT_PASS width={width} path={page.url.split(self.live_server_url)[-1]}',flush=True)
    def test_mobile_vertical_and_community(self):
        owner_cookie=self.session_cookie(self.owner)
        worker_cookie=self.session_cookie(self.worker)
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            a=self.session(browser,owner_cookie)
            b=self.session(browser,worker_cookie)
            try:
                owner=a.new_page(); worker=b.new_page()
                owner.goto(self.live_server_url+'/listings/new/')
                owner.get_by_label('Направление').select_option('freelance')
                owner.get_by_label('Название',exact=True).fill('Синтетический проект')
                owner.get_by_label('Описание и условия').fill('Python')
                owner.get_by_role('button',name='Сохранить').click()
                expect(owner.get_by_role('heading',name='Синтетический проект')).to_be_visible()
                worker.goto(self.live_server_url+'/?q=Python')
                self.layout(worker,[360,390,768,1440])
                worker.set_viewport_size({'width':390,'height':844})
                worker.get_by_role('link',name='Подробнее').click()
                worker.get_by_role('button',name='Откликнуться').click()
                expect(worker.get_by_text('Отклик отправлен.')).to_be_visible()
                owner.goto(self.live_server_url+'/me/')
                owner.get_by_role('button',name='Принять отклик').click()
                owner.get_by_role('link',name='Открыть договорённость').click()
                owner.get_by_label('Сообщение',exact=True).fill('Синтетическое сообщение')
                owner.get_by_role('button',name='Отправить',exact=True).click()
                worker.goto(owner.url)
                expect(worker.get_by_text('Синтетическое сообщение',exact=True)).to_be_visible()
                self.layout(worker,[360,390,768,1440])
                worker.set_viewport_size({'width':390,'height':844})
                worker.goto(self.live_server_url+'/community/')
                worker.get_by_role('link',name='Предложить идею').click()
                worker.get_by_label('Название',exact=True).fill('Синтетическая инициатива')
                worker.get_by_label('Описание',exact=True).fill('Проверка сообщества')
                worker.get_by_role('button',name='Сохранить').click()
                expect(worker.get_by_role('heading',name='Синтетическая инициатива')).to_be_visible()
                worker.get_by_role('button',name='Поддержать').click()
                expect(worker.get_by_text('Голосов: 1')).to_be_visible()
                self.layout(worker,[360,390,768,1440])
                worker.goto(self.live_server_url+'/support/')
                worker.get_by_label('Категория').select_option('technical')
                worker.get_by_label('Обращение').fill('Синтетическая ошибка')
                worker.get_by_role('button',name='Отправить обращение').click()
                expect(worker.get_by_text('Синтетическая ошибка')).to_be_visible()
            finally:
                a.close(); b.close(); browser.close()
        self.assertEqual((Listing.objects.count(),Application.objects.count(),Agreement.objects.count(),Message.objects.count(),Initiative.objects.count(),SupportTicket.objects.count()),(1,1,1,1,1,1))
