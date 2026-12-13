"""Synthetic browser check for PROD-A1; no production host access."""
from django.contrib.auth import get_user_model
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
