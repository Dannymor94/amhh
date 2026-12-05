from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Skill
from .account import publish
from .search import discover,matches_for_listing
from .saved_market import save_search
from .services import Rejected

class MarketMetadataTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_metadata_'+n)) for n in ('a','b')]
        self.base={'kind':'work','intent':'hire','format':'onsite','title':'Synthetic vacancy','description':'Conditions','capacity':1,'skills':['python'],'region':'Ростов','pay_mode':'range','pay_unit':'month','pay_min':100000,'pay_max':150000}
    def test_numeric_search_legacy_and_saved_filters(self):
        row=publish(self.b.pk,self.base)
        old=Listing.objects.create(owner=self.b,kind='work',intent='hire',title='Legacy',price_text='120 тыс.',expires_at=timezone.now()+timedelta(days=2))
        filters={'region':'ростов','pay_mode':'range','pay_unit':'month','pay_min':140000,'pay_max':160000}
        result=discover(self.a.pk,kind='work',filters=filters)
        self.assertEqual([x['id'] for x in result['listings']],[row.pk])
        self.assertEqual(result['listings'][0]['pay_label'],'100 000–150 000 ₽ за месяц')
        self.assertIn(old.pk,[x['id'] for x in discover(self.a.pk,kind='work')['listings']])
        search=save_search(self.a.pk,'','work','all','all',filters)
        self.assertEqual(search.pay_min,140000)
        self.assertEqual(save_search(self.a.pk,'','work','all','all',filters).pk,search.pk)
        with self.assertRaises(Rejected): publish(self.b.pk,self.base|{'pay_max':1})
        with self.assertRaises(ValueError): discover(self.a.pk,filters={'pay_mode':'range','pay_unit':'unspecified'})
    def test_known_incompatible_matches_excluded(self):
        seed=publish(self.a.pk,self.base|{'intent':'seek_job'})
        match=publish(self.b.pk,self.base)
        publish(self.b.pk,self.base|{'pay_min':200000,'pay_max':300000})
        publish(self.b.pk,self.base|{'region':'Москва'})
        publish(self.b.pk,self.base|{'pay_mode':'free','pay_unit':'unspecified','pay_min':0,'pay_max':0})
        self.assertEqual([x['id'] for x in matches_for_listing(seed.pk,self.a.pk)],[match.pk])
