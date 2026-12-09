from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.utils import timezone
from .models import Member,Listing,Agreement
from .account import update_listing
from .services import apply,accept,reconfirm_application,Rejected

class ListingEditTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_editor'))
        self.other=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_applicant'))
        self.listing=Listing.objects.create(owner=self.owner,title='Initial',description='Old terms',expires_at=timezone.now()+timedelta(days=2))
        self.data={'revision':0,'title':'New','description':'New terms','capacity':2,'format':'remote','skills':['python'],'price_text':'100','duration_text':'week'}
    def test_edit_cas_reconfirm_and_immutable_agreement(self):
        app=apply(self.listing.pk,self.other.pk,expected_content_revision=0)
        with self.assertRaises(Rejected): update_listing(self.other.pk,self.listing.pk,self.data)
        row=update_listing(self.owner.pk,self.listing.pk,self.data)
        self.assertEqual((row.revision,row.content_revision),(1,1))
        with self.assertRaises(Rejected): update_listing(self.owner.pk,row.pk,self.data)
        with self.assertRaises(Rejected): accept(app.pk,self.owner.pk)
        with self.assertRaises(Rejected): reconfirm_application(row.pk,self.other.pk,0)
        self.client.force_login(self.other.user)
        self.assertContains(self.client.get(f'/listings/{row.pk}/'),'Подтвердить отклик на новые условия')
        self.assertEqual(self.client.post(f'/listings/{row.pk}/apply/',{'action':'reconfirm','content_revision':1}).status_code,302)
        agreement=accept(app.pk,self.owner.pk)
        self.assertEqual(agreement.initial_terms,'New terms')
        with self.assertRaises(Rejected): update_listing(self.owner.pk,row.pk,self.data|{'revision':1,'description':'Changed'})
        agreement.refresh_from_db()
        self.assertEqual(agreement.terms,'New terms')
    def test_owner_edit_and_archived_detail(self):
        self.client.force_login(self.owner.user)
        url=f'/listings/{self.listing.pk}/edit/'
        response=self.client.get(url)
        self.assertEqual(self.listing.intent,'seek_service')
        self.assertContains(response,'<h1>Редактировать заказ</h1>',html=True)
        self.assertContains(response,'Название заказа')
        self.assertEqual(self.client.post(url,self.data|{'skills':'python'}).status_code,302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title,'New')
        self.listing.status='archived';self.listing.save(update_fields=['status'])
        self.assertEqual(self.client.get(f'/listings/{self.listing.pk}/').status_code,200)
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(f'/listings/{self.listing.pk}/').status_code,404)

    def test_draft_private_until_explicit_publish_and_copy_has_new_nonce(self):
        from uuid import uuid4
        from .account import publish
        from .lifecycle import transition
        data=self.data|{'kind':'freelance','intent':'offer_service','publish_nonce':uuid4()}
        item=publish(self.owner.pk,data,draft=True)
        self.assertEqual(publish(self.owner.pk,data,draft=True).pk,item.pk)
        with self.assertRaises(Rejected): publish(self.owner.pk,data)
        with self.assertRaises(Rejected): apply(item.pk,self.other.pk)
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(f'/listings/{item.pk}/').status_code,404)
        self.assertNotContains(self.client.get('/'),'New terms')
        self.assertEqual(self.client.get(f'/listings/new/?copy={item.pk}').status_code,404)
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get(f'/listings/{item.pk}/'),'Предпросмотр черновика')
        copy=self.client.get(f'/listings/new/?copy={item.pk}')
        self.assertEqual(copy.context['form'].initial['title'],'New')
        self.assertNotEqual(copy.context['form']['publish_nonce'].value(),data['publish_nonce'])
        update_listing(self.owner.pk,item.pk,self.data|{'description':'Revised draft'})
        item.refresh_from_db()
        transition(self.owner.pk,item.pk,item.revision,'publish')
        self.client.force_login(self.other.user)
        self.assertContains(self.client.get(f'/listings/{item.pk}/'),'Revised draft')
