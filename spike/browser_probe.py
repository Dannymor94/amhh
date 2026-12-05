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
                owner.get_by_role('button',name='Сохранить и опубликовать',exact=True).click()
                expect(owner.get_by_role('heading',name='Синтетический проект')).to_be_visible()
                worker.goto(self.live_server_url+'/?q=Python')
                self.layout(worker,[360,390,768,1440])
                worker.set_viewport_size({'width':390,'height':844})
                worker.get_by_role('link',name='Подробнее').click()
                worker.get_by_role('button',name='Откликнуться').click()
                expect(worker.get_by_text('Отклик отправлен.')).to_be_visible()
                owner.goto(self.live_server_url+'/me/')
                owner.get_by_role('button',name='Принять отклик').click()
                expect(owner.get_by_role('heading',name='Договорённость')).to_be_visible()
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
        from datetime import timedelta
        from django.utils import timezone
        from .models import Initiative,SupportTicket
        from .services import apply,accept,confirm
        from .initiative_review import grant_review
        from .appeals import escalate_due
        initiative=Initiative.objects.get()
        admin=Member.objects.get(user__username='demo_admin')
        teacher=Member.objects.get(user__username='demo_teacher')
        employer=Member.objects.get(user__username='demo_employer')
        task=accept(apply(initiative.listing_id,teacher.pk).pk,admin.pk)
        confirm(task.pk,admin.pk,1);confirm(task.pk,teacher.pk,1)
        grant_review(admin.pk,initiative.pk,employer.pk,7)
        SupportTicket.objects.update(created_at=timezone.now()-timedelta(hours=25))
        escalate_due(timezone.now())
        review_url=f'/community/initiative/{initiative.pk}/review/'
        from .models import Profile
        from .moderation import report
        from .contacts import send_request
        from .community import route_tickets
        specialist=Member.objects.get(user__username='demo_specialist')
        person=Profile.objects.get(member=teacher)
        person.contact_opt_in=True;person.save(update_fields=['contact_opt_in'])
        send_request(specialist.pk,person.pk,'Synthetic introduction')
        case=report(specialist.pk,'listing',listing,'Synthetic content review')
        admin.support_until=timezone.now()+timedelta(hours=1);admin.save(update_fields=['support_until'])
        route_tickets()
        case.ticket.refresh_from_db()
        self.assertEqual(case.ticket.assignee_id,admin.pk)
        review_content_url=f'/operations/content/{case.pk}/'
        profile_url=f'/profiles/{person.pk}/'
        from .learning import create as create_learning,change as change_learning
        group=create_learning(teacher.pk,'Практическое обучение (демо)','Синтетическая программа',5,timezone.localdate(),timezone.localdate()+timedelta(days=7),'Понедельник, 18:00 UTC','Python')
        change_learning(specialist.pk,group.pk,group.revision,'join')
        learning_url=f'/learning/groups/{group.pk}/'
        handoff_url=f'/support/{case.ticket_id}/handoff/'
        from .metrics import refresh as refresh_metrics
        refresh_metrics(timezone.now())
        plan=[
            (None,['/login/','/signup/','/account/recover/']),
            ('demo_specialist',['/','/?kind=people','/?kind=work','/?kind=learning','/?kind=freelance','/for-you/','/guide/','/more/','/me/','/me/profile/','/listings/new/',f'/listings/{listing}/',
                f'/agreements/{agreement}/thread/','/inbox/','/map/','/community/','/community/new/initiative/','/community/new/group/','/support/','/account/password/','/account/recovery-code/','/account/privacy/','/community/finance/','/community/budget/',review_url,profile_url,'/contacts/','/contacts/blocks/','/saved/','/membership/handover/','/learning/groups/','/learning/groups/?mode=mine','/learning/groups/new/',learning_url,'/moderation/mine/']),
            ('demo_employer',['/me/',f'/agreements/{agreement}/thread/',review_url,f'/listings/{listing}/edit/']),
            ('demo_teacher',[learning_url]),
            ('demo_rep',['/membership/','/membership/managed/']),
            ('demo_admin',['/guide/','/operations/','/operations/rules/','/support/','/community/','/operations/privacy/','/operations/audit/','/operations/failures/','/community/finance/','/community/budget/','/operations/escalations/',review_url,review_content_url,'/membership/managed/','/membership/handover/',handoff_url,'/operations/metrics/']),
            ('demo_pending',['/membership/status/','/account/privacy/']),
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


class MarketThemeProbe(LiveServerTestCase):
    def test_reverse_intent_and_theme_navigation(self):
        U=get_user_model()
        learner=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_theme_learner',password='Synthetic-test-only!63'))
        teacher=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_theme_teacher',password='Synthetic-test-only!63'))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            a=browser.new_context(viewport={'width':390,'height':844}); b=browser.new_context(viewport={'width':390,'height':844})
            try:
                owner=a.new_page(); responder=b.new_page()
                owner.set_default_timeout(10000); responder.set_default_timeout(10000)
                for page,who in [(owner,learner),(responder,teacher)]:
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill(who.user.username)
                    page.locator('#id_password').fill('Synthetic-test-only!63')
                    page.get_by_role('button',name='Войти').click()
                owner.get_by_role('link',name='Первые шаги · выбрать, что вам нужно').click()
                expect(owner.get_by_role('heading',name='Первые шаги и мои действия')).to_be_visible()
                for label,intent in [('Ищу работу','seek_job'),('Ищу сотрудника','hire'),('Ищу исполнителя','seek_service'),('Предлагаю услуги','offer_service'),('Хочу научиться','seek_learning'),('Могу научить','teach')]:
                    owner.get_by_role('link',name=label,exact=True).click()
                    expect(owner.locator('#id_intent')).to_have_value(intent)
                    owner.goto(self.live_server_url+'/guide/')
                owner.locator('nav.bottom').get_by_role('link',name='Обучение').click()
                expect(owner.get_by_role('heading',name='Рынок обучения')).to_be_visible()
                owner.get_by_role('link',name='Хочу научиться').click()
                expect(owner.locator('#id_intent')).to_have_value('seek_learning')
                owner.get_by_label('Название').fill('Синтетический запрос Python')
                owner.get_by_label('Описание и условия').fill('Учебный запрос')
                owner.locator('[data-editor-extra] summary').click()
                owner.locator('#id_format').select_option('course')
                owner.get_by_label('Нужные навыки через запятую').fill('Python')
                owner.get_by_role('button',name='Сохранить и опубликовать',exact=True).click()
                expect(owner.get_by_role('heading',name='Синтетический запрос Python')).to_be_visible()
                responder.goto(owner.url)
                responder.get_by_label('Сообщение к отклику (необязательно)').fill('Могу обучить')
                responder.get_by_role('button',name='Откликнуться').click()
                owner.goto(self.live_server_url+'/me/?domain=learning')
                owner.get_by_role('button',name='Принять отклик').click()
                expect(owner.get_by_role('heading',name='Договорённость')).to_be_visible()
                expect(owner.get_by_role('button',name='Подтвердить участие')).to_be_visible()
                responder.goto(owner.url)
                expect(responder.get_by_role('button',name='Подтвердить проведение обучения')).to_be_visible()
                owner.get_by_role('button',name='Подтвердить участие').click()
                responder.get_by_role('button',name='Подтвердить проведение обучения').click()
                responder.goto(self.live_server_url+'/for-you/')
                responder.reload()
                responder.goto(self.live_server_url+'/me/?domain=learning')
                responder.locator('[data-lane-nav] a[href="#finished"]').click()
                expect(responder.locator('#finished').get_by_role('link',name='Открыть договорённость')).to_be_visible()
                owner.goto(self.live_server_url+'/me/?domain=learning')
                owner.locator('[data-lane-nav] a[href="#finished"]').click()
                expect(owner.locator('#finished').get_by_role('link',name='Открыть договорённость')).to_be_visible()
                owner.goto(self.live_server_url+'/me/?domain=work')
                expect(owner.get_by_text('Синтетический запрос Python',exact=True)).to_have_count(0)
                checks=0
                for palette in ['forest','ocean','plum','sand']:
                    for mode in ['light','dark']:
                        owner.goto(self.live_server_url+'/more/')
                        owner.locator('.theme-control summary').click()
                        owner.locator('#appearance-palette').select_option(palette)
                        owner.locator('#appearance-mode').select_option(mode)
                        owner.locator('.theme-control summary').click()
                        for path in ['/?kind=work','/?kind=learning','/me/?domain=learning','/for-you/']:
                            owner.goto(self.live_server_url+path)
                            self.assertEqual(owner.locator('html').get_attribute('data-palette'),palette)
                            self.assertEqual(owner.locator('html').get_attribute('data-mode'),mode)
                            for width in [360,390,768,1440]:
                                owner.set_viewport_size({'width':width,'height':900})
                                result=owner.evaluate("""() => {const nav=document.querySelector(innerWidth<=720?'nav.bottom':'nav.nav');const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);return {overflow:document.documentElement.scrollWidth>innerWidth,active:nav.querySelectorAll('[aria-current=page]').length,duplicates:ids.length!==new Set(ids).size};}""")
                                self.assertEqual(result,{'overflow':False,'active':1,'duplicates':False},(path,width,palette,mode))
                                checks+=1
                        owner.set_viewport_size({'width':390,'height':844})
                self.assertEqual(checks,128)
                print(f'MARKET_THEME_MATRIX_PASS checks={checks} reverse_learning=1 domain_filter=1',flush=True)
            finally: a.close();b.close();browser.close()
        self.assertEqual(Agreement.objects.get().status,'completed')

class SimpleJourneyProbe(LiveServerTestCase):
    def test_quick_publish_reply_and_focus(self):
        U=get_user_model()
        a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_quick_a',password='Synthetic-test-only!63'))
        b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_quick_b',password='Synthetic-test-only!63'))
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            ca=browser.new_context(viewport={'width':390,'height':844}); cb=browser.new_context(viewport={'width':390,'height':844})
            try:
                owner=ca.new_page(); worker=cb.new_page()
                for page,who in [(owner,a),(worker,b)]:
                    page.set_default_timeout(10000)
                    page.goto(self.live_server_url+'/login/')
                    page.locator('#id_username').fill(who.user.username)
                    page.locator('#id_password').fill('Synthetic-test-only!63')
                    page.get_by_role('button',name='Войти').click()
                    page.locator('nav.bottom').get_by_role('link',name='Главная').click()
                # Count actual clicks from home; text entry excluded.
                clicks=0
                owner.locator('.goal-grid').get_by_role('link',name='Ищу исполнителя',exact=True).click(); clicks+=1
                expect(owner.locator('#id_intent')).to_have_value('seek_service')
                expect(owner.locator('#id_format')).not_to_be_visible()
                owner.get_by_label('Название').fill('Quick synthetic Python')
                owner.get_by_label('Описание и условия').fill('Quick synthetic task')
                owner.get_by_role('button',name='Сохранить и опубликовать',exact=True).click(); clicks+=1
                expect(owner.get_by_role('heading',name='Quick synthetic Python')).to_be_visible()
                self.assertEqual(clicks,2)
                publish_clicks=clicks
                clicks=0
                worker.locator('#quick-q').fill('Quick')
                worker.locator('.quick-search').get_by_role('button',name='Найти').click(); clicks+=1
                worker.get_by_role('link',name='Quick synthetic Python',exact=True).click(); clicks+=1
                worker.get_by_role('button',name='Откликнуться',exact=True).click(); clicks+=1
                expect(worker.get_by_text('Отклик отправлен.')).to_be_visible()
                self.assertEqual(clicks,3)
                reply_clicks=clicks
                owner.reload()
                clicks=0
                owner.get_by_role('link',name='Уведомления',exact=True).click(); clicks+=1
                owner.get_by_role('link',name='Рассмотреть отклик',exact=True).click(); clicks+=1
                expect(owner.locator('#incoming')).to_be_visible()
                expect(owner.locator('#finished')).not_to_be_visible()
                owner.get_by_role('button',name='Принять отклик').click(); clicks+=1
                expect(owner.get_by_role('heading',name='Договорённость')).to_be_visible()
                self.assertEqual(clicks,3)
                print(f'UX_SIMPLE_CLICKS_PASS publish={publish_clicks} search_and_reply={reply_clicks} inbox_accept={clicks}',flush=True)
            finally: ca.close();cb.close();browser.close()
        self.assertEqual(Agreement.objects.count(),1)
