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
        self.assertContains(self.client.get(url),'Редактировать объявление')
        self.assertEqual(self.client.post(url,self.data|{'skills':'python'}).status_code,302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.title,'New')
        self.listing.status='archived';self.listing.save(update_fields=['status'])
        self.assertEqual(self.client.get(f'/listings/{self.listing.pk}/').status_code,200)
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.get(f'/listings/{self.listing.pk}/').status_code,404)
