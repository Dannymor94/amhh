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
