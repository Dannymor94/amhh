"""Actual browser probe, explicit CI invocation, synthetic sessions only."""
from django.contrib.auth import get_user_model
from django.test import LiveServerTestCase
from playwright.sync_api import sync_playwright, expect
from .models import Member, Listing, Application, Agreement, Message, Initiative, SupportTicket, Review, Gratitude, MembershipDecision

class BrowserProbe(LiveServerTestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_browser_owner',password='Synthetic-test-only!63'))
        self.worker=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_browser_worker',password='Synthetic-test-only!63'))
    def layout(self,page,widths):
        for width in widths:
            page.set_viewport_size({'width':width,'height':900})
            expect(page.locator('main')).to_be_visible()
            self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),
                f'horizontal overflow at {width}px on {page.url}')
            print(f'BROWSER_LAYOUT_PASS width={width} path={page.url.split(self.live_server_url)[-1]}',flush=True)
    def test_mobile_vertical_and_community(self):
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            a=browser.new_context(viewport={'width':390,'height':844})
            b=browser.new_context(viewport={'width':390,'height':844})
            try:
                owner=a.new_page(); worker=b.new_page()
                owner.set_default_timeout(10000); worker.set_default_timeout(10000)
                for page,username in [(owner,'synthetic_browser_owner'),(worker,'synthetic_browser_worker')]:
                    response=page.goto(self.live_server_url+'/login/')
                    self.assertEqual(response.status,200)
                    page.locator('#id_username').fill(username)
                    page.locator('#id_password').fill('Synthetic-test-only!63')
                    page.get_by_role('button',name='Войти').click()
                    expect(page.get_by_role('heading',name='Найдите свою возможность')).to_be_visible()
                response=owner.goto(self.live_server_url+'/listings/new/')
                self.assertEqual(response.status,200)
                expect(owner.get_by_role('heading',name='Новое объявление')).to_be_visible()
                owner.get_by_label('Направление').select_option('freelance')
                owner.get_by_label('Название').fill('Синтетический проект')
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
                owner.get_by_label('Сообщение').fill('Синтетическое сообщение')
                owner.get_by_role('button',name='Отправить',exact=True).click()
                worker.goto(owner.url)
                expect(worker.get_by_text('Синтетическое сообщение',exact=True)).to_be_visible()
                self.layout(worker,[360,390,768,1440])
                worker.set_viewport_size({'width':390,'height':844})
                owner.get_by_role('button',name='Подтвердить результат').click()
                expect(owner.get_by_text('Вы подтвердили результат. Ожидается вторая сторона.')).to_be_visible()
                worker.reload()
                worker.get_by_role('button',name='Подтвердить результат').click()
                expect(worker.get_by_role('heading',name='Благодарность')).to_be_visible()
                worker.get_by_label('Оценка').select_option('5')
                worker.get_by_label('Отзыв').fill('Отзыв исполнителя')
                worker.get_by_role('button',name='Оставить отзыв').click()
                owner.reload()
                expect(owner.get_by_text('Отзыв исполнителя',exact=True)).to_have_count(0)
                owner.get_by_label('Оценка').select_option('4')
                owner.get_by_label('Отзыв').fill('Отзыв заказчика')
                owner.get_by_role('button',name='Оставить отзыв').click()
                expect(owner.get_by_text('Отзыв исполнителя',exact=True)).to_be_visible()
                owner.get_by_role('button',name='Поблагодарить').click()
                expect(owner.get_by_text('Благодарность отмечена.')).to_be_visible()
                worker.goto(self.live_server_url+'/community/')
                worker.get_by_role('link',name='Предложить идею').click()
                worker.get_by_label('Название').fill('Синтетическая инициатива')
                worker.get_by_label('Описание').fill('Проверка сообщества')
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
        self.assertEqual(Agreement.objects.get().status,'completed')
        self.assertEqual((Review.objects.count(),Gratitude.objects.count()),(2,1))
        self.assertEqual(set(Review.objects.values_list('body',flat=True)),{'Отзыв исполнителя','Отзыв заказчика'})

    def test_invitation_registration_and_approval(self):
        U=get_user_model()
        Member.objects.create(active=True,unit=3,role='unit_representative',user=U.objects.create_user(username='synthetic_browser_rep',password='Synthetic-test-only!63'))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            a=browser.new_context(viewport={'width':390,'height':844})
            b=browser.new_context(viewport={'width':390,'height':844})
            try:
                rep=a.new_page(); candidate=b.new_page()
                rep.set_default_timeout(10000); candidate.set_default_timeout(10000)
                rep.goto(self.live_server_url+'/login/')
                rep.locator('#id_username').fill('synthetic_browser_rep')
                rep.locator('#id_password').fill('Synthetic-test-only!63')
                rep.get_by_role('button',name='Войти').click()
                rep.locator('nav.bottom').get_by_role('link',name='Ещё').click()
                rep.get_by_role('link',name='Приглашения').click()
                rep.get_by_label('Номер юнита').fill('3')
                rep.get_by_role('button',name='Создать приглашение').click()
                token=rep.locator('#invitation-token').inner_text()
                self.assertGreaterEqual(len(token),20)
                candidate.goto(self.live_server_url+'/signup/')
                candidate.locator('#id_username').fill('synthetic_browser_candidate')
                candidate.locator('#id_password1').fill('Synthetic-test-only!84')
                candidate.locator('#id_password2').fill('Synthetic-test-only!84')
                candidate.get_by_label('Код приглашения').fill(token)
                candidate.get_by_role('button',name='Сохранить').click()
                expect(candidate.get_by_role('heading',name='Заявка на членство')).to_be_visible()
                candidate.goto(self.live_server_url+'/login/')
                candidate.locator('#id_username').fill('synthetic_browser_candidate')
                candidate.locator('#id_password').fill('Synthetic-test-only!84')
                candidate.get_by_role('button',name='Войти').click()
                expect(candidate.get_by_role('heading',name='Заявка на членство')).to_be_visible()
                self.assertEqual(candidate.request.get(self.live_server_url+'/').status,404)
                rep.goto(self.live_server_url+'/membership/')
                expect(rep.get_by_text('synthetic_browser_candidate · юнит 3')).to_be_visible()
                rep.get_by_role('button',name='Подтвердить',exact=True).click()
                candidate.get_by_role('link',name='Проверить статус').click()
                expect(candidate.get_by_role('heading',name='Найдите свою возможность')).to_be_visible()
                candidate.goto(self.live_server_url+'/more/')
                expect(candidate.get_by_role('link',name='Приглашения')).to_have_count(0)
                candidate.get_by_role('button',name='Выйти').click()
                expect(candidate.get_by_role('heading',name='Вход в AM HH')).to_be_visible()
                self.assertEqual(candidate.request.get(self.live_server_url+'/').status,404)
            finally:
                a.close(); b.close(); browser.close()
        self.assertTrue(Member.objects.get(user__username='synthetic_browser_candidate').active)
        self.assertEqual(MembershipDecision.objects.count(),1)


class DemoScreenProbe(LiveServerTestCase):
    def test_seeded_screens_layout_and_label_integrity(self):
        # Seed is called directly only inside the disposable Django test DB.
        from .demo_seed import seed
        creds=seed()
        listing=Listing.objects.filter(kind='work').first().pk
        agreement=Agreement.objects.get().pk
        plan=[
            (None,['/login/','/signup/']),
            ('demo_specialist',['/','/?kind=people','/?kind=work','/?kind=learning','/?kind=freelance','/for-you/','/more/','/me/','/me/profile/','/listings/new/',f'/listings/{listing}/',
                f'/agreements/{agreement}/thread/','/inbox/','/map/','/community/','/community/new/initiative/','/community/new/group/','/support/']),
            ('demo_employer',['/me/',f'/agreements/{agreement}/thread/']),
            ('demo_rep',['/membership/']),
            ('demo_admin',['/operations/','/operations/rules/','/support/','/community/']),
            ('demo_pending',['/membership/status/']),
        ]
        checks=0
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for username,paths in plan:
                    context=browser.new_context(viewport={'width':390,'height':844})
                    try:
                        page=context.new_page()
                        page.set_default_timeout(10000)
                        if username:
                            page.goto(self.live_server_url+'/login/')
                            page.locator('#id_username').fill(username)
                            page.locator('#id_password').fill(creds['password'])
                            page.get_by_role('button',name='Войти').click()
                        for path in paths:
                            response=page.goto(self.live_server_url+path)
                            self.assertEqual(response.status,200,(username,path))
                            expect(page.locator('main')).to_be_visible()
                            expect(page.locator('main h1')).to_have_count(1)
                            for width in [360,390,768,1440]:
                                page.set_viewport_size({'width':width,'height':900})
                                result=page.evaluate("""() => {
                                  const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
                                  return {overflow:document.documentElement.scrollWidth>window.innerWidth,
                                    duplicates:ids.length!==new Set(ids).size,
                                    brokenLabels:[...document.querySelectorAll('label[for]')].filter(e=>!document.getElementById(e.htmlFor)).length};
                                }""")
                                self.assertEqual(result,{'overflow':False,'duplicates':False,'brokenLabels':0},(username,path,width))
                                checks+=1
                            print(f'DEMO_SCREEN_PASS role={username or "anonymous"} path={path} widths=4',flush=True)
                    finally: context.close()
            finally: browser.close()
        self.assertEqual(checks,4*sum(len(paths) for _,paths in plan))
        print(f'DEMO_SCREEN_MATRIX_PASS screens={checks//4} checks={checks}',flush=True)
