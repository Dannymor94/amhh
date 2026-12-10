from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member,Listing
from .account import publish,update_listing,ListingForm
from .services import Rejected
from .lifecycle import transition

class ReleaseCityTests(TransactionTestCase):
    def setUp(self):
        self.member=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_city'))
        self.base={'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1,'format':'hybrid','region':'   '}
    def test_publication_and_draft_lifecycle(self):
        actor=self.member.pk
        with self.assertRaises(Rejected): publish(actor,self.base)
        draft=publish(actor,self.base,draft=True)
        self.assertEqual(draft.status,'draft')
        with self.assertRaises(Rejected): transition(actor,draft.pk,draft.revision,'publish')
        draft=update_listing(actor,draft.pk,self.base|{'revision':draft.revision,'title':'Edited draft'})
        draft=update_listing(actor,draft.pk,self.base|{'revision':draft.revision,'region':'  Ростов-на-Дону  '})
        item=transition(actor,draft.pk,draft.revision,'publish')
        self.assertEqual(item.region,'Ростов-на-Дону')
        self.assertEqual(item.status,'active')
        with self.assertRaises(Rejected): update_listing(actor,item.pk,self.base|{'revision':item.revision})
        for kind,intent in [('freelance','seek_service'),('freelance','offer_service'),('work','seek_job')]:
            data=self.base|{'kind':kind,'intent':intent,'format':'onsite'}
            with self.assertRaises(Rejected): publish(actor,data)
            self.assertEqual(publish(actor,data|{'format':'remote'}).region,'')
        self.assertEqual(publish(actor,self.base|{'kind':'learning','intent':'teach','format':'course'}).region,'')
    def test_legacy_and_form(self):
        actor=self.member.pk
        item=publish(actor,self.base|{'format':'remote'})
        Listing.objects.filter(pk=item.pk).update(format='onsite')
        item.refresh_from_db()
        with self.assertRaises(Rejected): transition(actor,item.pk,item.revision,'renew')
        self.assertEqual(Listing.objects.get(pk=item.pk).status,'active')
        form=ListingForm(self.base|{'publish_nonce':uuid4()})
        self.assertFalse(form.is_valid())
        self.assertIn('region',form.errors)
        form=ListingForm(self.base|{'publish_nonce':uuid4()})
        form.allow_missing_city=True
        self.assertTrue(form.is_valid(),form.errors)
        self.client.force_login(self.member.user)
        url='/listings/new/?intent=hire'
        self.assertContains(self.client.post(url,self.base|{'publish_nonce':uuid4(),'action':'preview'}),'Укажите город')
        self.assertEqual(self.client.post(url,self.base|{'publish_nonce':uuid4(),'action':'draft'}).status_code,302)
