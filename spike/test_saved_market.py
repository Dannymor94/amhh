from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,FavoriteListing,SavedSearch,Notification
from .saved_market import favorite,save_search,remove_search
from .services import Rejected
from .search import discover

class SavedMarketTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.c=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_saved_'+n)) for n in ('a','b','c')]
        self.remote=Listing.objects.create(owner=self.b,kind='work',intent='hire',format='remote',title='PRIVATE REMOTE',expires_at=timezone.now()+timedelta(days=2))
        self.onsite=Listing.objects.create(owner=self.b,kind='work',intent='hire',format='onsite',title='Onsite',expires_at=timezone.now()+timedelta(days=2))
    def test_bookmarks_private_idempotent_and_hide_on_moderation(self):
        favorite(self.a.pk,self.remote.pk,'add')
        favorite(self.a.pk,self.remote.pk,'add')
        self.assertEqual(FavoriteListing.objects.count(),1)
        self.assertFalse(Notification.objects.exists())
        self.client.force_login(self.c.user)
        self.assertNotContains(self.client.get('/saved/'),'PRIVATE REMOTE')
        favorite(self.c.pk,self.remote.pk,'remove')
        self.assertEqual(FavoriteListing.objects.count(),1)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/saved/'),'PRIVATE REMOTE')
        self.remote.moderation_hidden=True;self.remote.save()
        self.assertNotContains(self.client.get('/saved/'),'PRIVATE REMOTE')
        with self.assertRaises(Rejected): favorite(self.c.pk,self.remote.pk,'add')
        favorite(self.a.pk,self.remote.pk,'remove')
        self.assertFalse(FavoriteListing.objects.exists())
    def test_saved_filters_and_format(self):
        row=save_search(self.a.pk,'  Python  ','work','offer','remote')
        self.assertEqual(save_search(self.a.pk,'Python','work','offer','remote').pk,row.pk)
        with self.assertRaises(Rejected): remove_search(self.c.pk,row.pk)
        with self.assertRaises(Rejected): save_search(self.a.pk,'','bad','all','all')
        data=discover(self.a.pk,kind='work',fmt='remote')
        self.assertEqual([x['id'] for x in data['listings']],[self.remote.pk])
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/saved/'),'Python')
        self.assertContains(self.client.get('/saved/'),'format=remote')
        self.assertEqual(self.client.post(f'/saved/searches/{row.pk}/remove/').status_code,302)
        self.assertFalse(SavedSearch.objects.exists())
