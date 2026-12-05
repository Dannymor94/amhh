from django.test import TransactionTestCase
from django.contrib.auth import get_user_model
from .models import Member
from .account import publish,workspace
from .search import discover
from .services import apply,accept,confirm

class UIIntegrationTests(TransactionTestCase):
    def setUp(self):
        self.a=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_ui_a'))
        self.b=Member.objects.create(active=True,unit=2)
    def listing(self,kind,intent,fmt):
        return publish(self.a.pk,{'kind':kind,'intent':intent,'format':fmt,'title':'Synthetic '+fmt,'description':'Details','capacity':1,'skills':['python']})
    def test_scoped_domain_board_and_learning_format(self):
        a,b=self.a,self.b
        work=self.listing('work','hire','remote')
        course=self.listing('learning','seek_learning','course')
        mentor=self.listing('learning','teach','mentoring')
        rows=discover(b.pk,'','learning','all','course')['listings']
        self.assertEqual([x['id'] for x in rows],[course.pk])
        self.assertEqual(rows[0]['skills'],['python'])
        g=accept(apply(course.pk,b.pk).pk,a.pk)
        self.assertEqual([x['id'] for x in workspace(a.pk,'learning')['ongoing']],[g.pk])
        self.assertEqual(workspace(a.pk,'work')['agreements'],[])
        confirm(g.pk,a.pk,1,'attended');confirm(g.pk,b.pk,1,'delivered')
        self.assertEqual([x['id'] for x in workspace(a.pk,'learning')['finished']],[g.pk])
        self.client.force_login(a.user)
        self.assertContains(self.client.get('/me/?domain=learning'),'Synthetic course')
        self.assertNotContains(self.client.get('/me/?domain=learning'),'Synthetic remote')
        self.assertContains(self.client.get('/?kind=learning&format=mentoring'),'Synthetic mentoring')
        self.assertNotContains(self.client.get('/?kind=learning&format=mentoring'),'Synthetic remote')
        self.assertEqual(self.client.get('/me/?domain=invalid').status_code,404)

    def test_workspace_pages_do_not_bury_ongoing_agreement(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Listing,Application,Agreement
        active=self.listing('work','hire','remote')
        g=accept(apply(active.pk,self.b.pk).pk,self.a.pk)
        # Fill completed history with synthetic rows without 51 separate outcome events.
        for n in range(51):
            row=Listing.objects.create(owner=self.a,kind='work',intent='hire',title=f'History {n}',expires_at=timezone.now()+timedelta(days=1))
            app=Application.objects.create(listing=row,member=self.b,accepted=True,status='accepted')
            Agreement.objects.create(application=app,status='completed',owner_role='employer',applicant_role='jobseeker')
        data=workspace(self.a.pk,'work')
        self.assertEqual([x['id'] for x in data['ongoing']],[g.pk])
        self.assertEqual(len(data['finished']),50)
        self.assertEqual(data['navigation']['finished']['next'],2)
        second=workspace(self.a.pk,'work',{'finished':2})
        self.assertEqual(len(second['finished']),1)
        self.assertEqual([x['id'] for x in second['ongoing']],[g.pk])
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/me/?domain=work&finished=2'),'History 0')
        self.assertContains(self.client.get('/me/?domain=work&finished=2'),'Synthetic remote')
    def test_accepted_listing_links_only_own_agreement(self):
        course=self.listing('learning','seek_learning','course')
        b=self.b
        b.user=get_user_model().objects.create_user(username='synthetic_ui_b');b.save(update_fields=['user'])
        g=accept(apply(course.pk,b.pk).pk,self.a.pk)
        self.client.force_login(b.user)
        self.assertContains(self.client.get(f'/listings/{course.pk}/'),'Отклик принят.')
        self.assertContains(self.client.get(f'/listings/{course.pk}/'),f'/agreements/{g.pk}/thread/')
        outsider=Member.objects.create(active=True,unit=3,user=get_user_model().objects.create_user(username='synthetic_ui_other'))
        self.client.force_login(outsider.user)
        self.assertNotContains(self.client.get(f'/listings/{course.pk}/'),f'/agreements/{g.pk}/thread/')
        self.assertEqual(self.client.get(f'/agreements/{g.pk}/thread/').status_code,404)

    def test_notification_focus_and_direct_accept_preserve_scope(self):
        course=self.listing('learning','seek_learning','course')
        b=self.b
        b.user=get_user_model().objects.create_user(username='synthetic_ui_focus_b');b.save(update_fields=['user'])
        app=apply(course.pk,b.pk)
        url=f'/me/?focus_lane=incoming&focus_id={app.pk}'
        self.client.force_login(b.user)
        self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(url),'Synthetic course')
        self.assertContains(self.client.get('/inbox/'),f'focus_lane=incoming&amp;focus_id={app.pk}#incoming')
        result=self.client.post(f'/applications/{app.pk}/accept/',{'content_revision':0,'open_thread':'1'})
        self.assertEqual(result.status_code,302)
        from .models import Agreement
        agreement=Agreement.objects.get(application=app)
        self.assertEqual(result.url,f'/agreements/{agreement.pk}/thread/')
        self.assertEqual(self.client.get('/me/?focus_lane=incoming&focus_id=99999999').status_code,404)
        self.assertEqual(self.client.get('/me/?focus_lane=invalid&focus_id=1').status_code,404)
