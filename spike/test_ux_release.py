from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member
from .account import publish,workspace
from .services import apply

class UXReleaseTests(TransactionTestCase):
    def test_workspace_domain_filters_are_disjoint(self):
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_ux_release_'+n))
        a,b=member('a'),member('b')
        for kind,intent in [('work','hire'),('freelance','seek_service'),('learning','teach')]:
            l=publish(a.pk,{'kind':kind,'intent':intent,'title':'Synthetic '+kind,'description':'Terms','capacity':1})
            apply(l.pk,b.pk)
        for domain in ('work','freelance','learning'):
            owner=workspace(a.pk,domain)
            applicant=workspace(b.pk,domain)
            self.assertEqual([x['kind'] for x in owner['own']],[domain])
            self.assertEqual([x['listing__kind'] for x in owner['incoming']],[domain])
            self.assertEqual([x['listing__kind'] for x in applicant['outgoing']],[domain])
        self.assertEqual(len(workspace(a.pk)['incoming']),3)
        self.client.force_login(a.user)
        self.assertContains(self.client.get('/?kind=freelance'),'Фриланс и услуги')
        self.assertContains(self.client.get('/me/?domain=work'),'Отклики и сотрудничество')
        self.assertNotContains(self.client.get('/me/?domain=work'),'Synthetic freelance')
