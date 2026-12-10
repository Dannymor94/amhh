from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member,Profile
from .account import publish
from .search import discover

class MarketDirectoryTests(TransactionTestCase):
    def test_scoped_directories_and_defaults(self):
        def person(n,visible=True):
            m=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_directory_'+n))
            p=Profile.objects.create(member=m,headline=n,discoverable=visible)
            return m,p
        a,pa=person('Viewer')
        b,pb=person('Provider')
        c,pc=person('Teacher')
        d,pd=person('Private',False)
        for m,intent,kind in [(b,'offer_service','freelance'),(c,'teach','learning'),(d,'offer_service','freelance')]:
            publish(m.pk,{'kind':kind,'intent':intent,'title':'Synthetic '+intent,'description':'Terms','capacity':1})
        publish(b.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        publish(c.pk,{'kind':'work','intent':'seek_job','title':'Synthetic job search','description':'Terms','capacity':1})
        self.assertEqual([r['id'] for r in discover(a.pk,kind='providers')['profiles']],[pb.pk])
        self.assertEqual([r['id'] for r in discover(a.pk,kind='teachers')['profiles']],[pc.pk])
        self.assertNotIn(pd.pk,[r['id'] for r in discover(a.pk,kind='candidates')['profiles']])
        self.client.force_login(a.user)
        self.assertContains(self.client.get('/?kind=work'),'Synthetic vacancy')
        self.assertNotContains(self.client.get('/?kind=work'),'Synthetic job search')
        self.assertContains(self.client.get('/?kind=work&side=all'),'Synthetic job search')
        self.assertContains(self.client.get('/?kind=providers'),'Исполнители')
        self.assertContains(self.client.get('/?kind=teachers'),'Преподаватели')
        self.assertContains(self.client.get('/?kind=candidates'),'Кандидаты')
        for kind in ('candidates','providers','teachers'):
            response=self.client.get('/?kind='+kind)
            self.assertContains(response,'aria-label="Каталог направления"')
            self.assertNotContains(response,'id="pay-mode"')
            self.assertNotContains(response,'id="market-results"')
