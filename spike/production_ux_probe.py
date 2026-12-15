"""Synthetic browser check for PROD-A1; no production host access."""
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.test import LiveServerTestCase, override_settings
from playwright.sync_api import sync_playwright
from .membership import issue, decide
from .models import Member, Invitation, SupportTicket
from .ux_live_probe import LAB_MIDDLEWARE, browser_db_check

@override_settings(MIDDLEWARE=LAB_MIDDLEWARE)
class ProductionEntryProbe(LiveServerTestCase):
    def test_invite_and_feedback(self):
        rep=Member.objects.create(active=True,unit=1,role='unit_representative')
        token=issue(rep.pk,1)
        password='Synthetic-only!493'
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for width in (320,390,1440):
                    page=browser.new_page(viewport={'width':width,'height':900})
                    try:
                        page.goto(self.live_server_url+'/signup/')
                        self.assertTrue(page.get_by_role('button',name='Зарегистрироваться').is_visible())
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    finally:
                        page.close()
                page=browser.new_page(viewport={'width':390,'height':844})
                page.goto(self.live_server_url+'/signup/#invite='+token)
                self.assertTrue(page.locator('#id_token').input_value()==token)
                self.assertFalse('#invite=' in page.url)
                self.assertFalse(browser_db_check(lambda: Invitation.objects.filter(used_by__isnull=False).exists()))
                page.locator('#id_username').fill('synthetic_prod_entry')
                page.locator('#id_password1').fill(password)
                page.locator('#id_password2').fill(password)
                page.get_by_role('button',name='Зарегистрироваться').click()
                page.get_by_role('heading',name='Заявка на членство').wait_for()
                member_id=browser_db_check(lambda: Member.objects.get(user__username='synthetic_prod_entry',active=False).pk)
                page.get_by_role('link',name='Войти',exact=True).click()
                page.locator('#id_username').fill('synthetic_prod_entry')
                page.locator('#id_password').fill(password)
                page.get_by_role('button',name='Войти',exact=True).click()
                page.get_by_role('heading',name='Заявка на членство').wait_for()
                browser_db_check(lambda: decide(rep.pk,member_id,True).pk)
                page.goto(self.live_server_url+'/')
                for width in (320,390,1440):
                    page.set_viewport_size({'width':width,'height':844})
                    self.assertTrue(page.locator('.feedback-entry').is_visible())
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                page.set_viewport_size({'width':390,'height':844})
                page.locator('.feedback-entry').click()
                page.locator('#id_body').fill('Synthetic feedback browser')
                page.get_by_role('button',name='Отправить обращение').click()
                page.locator('#feedback-receipt').wait_for()
                self.assertEqual(browser_db_check(lambda: SupportTicket.objects.filter(author_id=member_id,body='Synthetic feedback browser').count()),1)
                page.reload()
                self.assertEqual(page.locator('#feedback-receipt').count(),0)
                print('PROD_A1_BROWSER_PASS widths=320,390,1440 invite_and_feedback=PASS',flush=True)
            finally:
                browser.close()

    def test_self_signup_and_independent_admin_review(self):
        from .models import Notification
        password='Synthetic-only!493'
        admin=Member.objects.create(active=True,unit=1,role='central_admin',
            user=get_user_model().objects.create_user(username='synthetic_signup_browser_admin',password=password))
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                for width in (320,390,1440):
                    page=browser.new_page(viewport={'width':width,'height':900})
                    try:
                        page.goto(self.live_server_url+'/register/')
                        self.assertEqual(page.locator('#self-signup-form input:not([type=hidden])').count(),4)
                        self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                        self.assertEqual(page.locator('#id_token').count(),0)
                    finally:
                        page.close()
                user=browser.new_page(viewport={'width':390,'height':844})
                user.goto(self.live_server_url+'/login/')
                user.get_by_role('link',name='Зарегистрироваться',exact=True).click()
                user.locator('#id_first_name').fill('Синтетический участник')
                user.locator('#id_username').fill('synthetic_signup_browser_member')
                user.locator('#id_password1').fill(password)
                user.locator('#id_password2').fill('mismatch')
                self.assertEqual(user.locator('#password-match').inner_text(),'Пароли не совпадают')
                user.get_by_role('button',name='Зарегистрироваться').click()
                self.assertFalse(browser_db_check(lambda:Member.objects.filter(user__username='synthetic_signup_browser_member').exists()))
                user.locator('#id_password2').fill(password)
                self.assertEqual(user.locator('#password-match').inner_text(),'Пароли совпадают')
                user.get_by_role('button',name='Зарегистрироваться').click()
                user.wait_for_url('**/for-you/')
                member_id=browser_db_check(lambda:Member.objects.get(user__username='synthetic_signup_browser_member',active=True).pk)
                self.assertEqual(user.request.get(self.live_server_url+'/').status,200)
                self.assertEqual(user.request.get(self.live_server_url+'/membership/new/').status,404)
                self.assertEqual(browser_db_check(lambda:Notification.objects.filter(member_id=admin.pk,kind='new_member',object_id=member_id).count()),1)
                operator=browser.new_page(viewport={'width':390,'height':844})
                operator.goto(self.live_server_url+'/login/')
                operator.locator('#id_username').fill('synthetic_signup_browser_admin')
                operator.locator('#id_password').fill(password)
                operator.get_by_role('button',name='Войти',exact=True).click()
                operator.goto(self.live_server_url+'/inbox/')
                operator.get_by_role('button',name='Открыть участника').click()
                operator.get_by_role('heading',name='Синтетический участник').wait_for()
                operator.get_by_role('button',name='Проверен',exact=True).click()
                operator.get_by_text('Участник проверен.',exact=True).wait_for()
                self.assertEqual(user.request.get(self.live_server_url+'/').status,200)
                print('MVP_SELF_SIGNUP_BROWSER_PASS widths=320,390,1440 mismatch=1 immediate_access=1 admin_notice=1 review=1',flush=True)
            finally:
                browser.close()

    def test_publication_chooser_two_clicks_from_home(self):
        password='Synthetic-only!493'
        member=Member.objects.create(active=True,unit=0,
            user=get_user_model().objects.create_user(username='synthetic_choose_member',password=password),
            self_registered_at=timezone.now())
        from .models import Listing,Profile
        with sync_playwright() as p:
            browser=p.chromium.launch(channel='chrome',headless=True,args=['--no-sandbox'])
            try:
                page=browser.new_page(viewport={'width':390,'height':844})
                page.goto(self.live_server_url+'/login/')
                page.locator('#id_username').fill(member.user.username)
                page.locator('#id_password').fill(password)
                page.get_by_role('button',name='Войти',exact=True).click()
                for width in (320,390,1440):
                    page.set_viewport_size({'width':width,'height':844})
                    page.goto(self.live_server_url+'/for-you/')
                    page.locator('main').get_by_role('link',name='Создать объявление',exact=True).click()
                    page.wait_for_url('**/publish/')
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    self.assertEqual(page.locator('#publication-choices a').count(),6)
                page.set_viewport_size({'width':390,'height':844})
                for intent in ('seek_job','hire','seek_service','offer_service','seek_learning','teach'):
                    page.goto(self.live_server_url+'/for-you/')
                    page.locator('main').get_by_role('link',name='Создать объявление',exact=True).click()
                    page.locator('#publication-choices a[href$="intent='+intent+'"]').click()
                    page.wait_for_url('**/listings/new/?intent='+intent)
                    self.assertEqual(page.locator('#id_intent').input_value(),intent)
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                self.assertFalse(browser_db_check(lambda:Listing.objects.filter(owner_id=member.pk).exists()))
                self.assertFalse(browser_db_check(lambda:Profile.objects.filter(member_id=member.pk).exists()))
                print('MVP_PUBLICATION_CHOOSER_PASS widths=320,390,1440 intents=6 clicks=2 no_side_effects=1',flush=True)
            finally:
                browser.close()
