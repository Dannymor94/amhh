from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, Client
from .models import Member, Profile, Listing, Application, Agreement

class AccountTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.owner=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_owner'))
        self.worker=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_worker'))
        self.other=Member.objects.create(active=True,unit=3,user=U.objects.create_user(username='synthetic_other'))
    def test_profile_self_service_and_opt_in(self):
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.post('/me/profile/',{'headline':'Инженер','skills':'Python, python, SQL','member':self.worker.pk}).status_code,302)
        p=Profile.objects.get()
        self.assertEqual(p.member_id,self.owner.pk)
        self.assertFalse(p.discoverable)
        self.assertEqual(p.skills.count(),2)
        self.assertEqual(self.client.post('/me/profile/',{'headline':'Инженер','discoverable':'on','skills':'Python'}).status_code,302)
        p.refresh_from_db()
        self.assertTrue(p.discoverable)
        self.assertEqual(p.skills.count(),1)
        self.owner.active=False
        self.owner.save()
        self.assertEqual(self.client.post('/me/profile/',{'headline':'Other'}).status_code,404)
    def test_publish_apply_accept_and_scoped_workspace(self):
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.post('/listings/new/',{'kind':'work','title':'Synthetic vacancy','description':'Conditions','capacity':1,'owner':self.other.pk,'publish_nonce':uuid4()}).status_code,302)
        l=Listing.objects.get()
        self.assertEqual(l.owner_id,self.owner.pk)
        self.client.force_login(self.worker.user)
        self.assertEqual(self.client.post(f'/listings/{l.pk}/apply/').status_code,302)
        app=Application.objects.get()
        self.client.force_login(self.other.user)
        self.assertNotContains(self.client.get('/me/'),'Synthetic vacancy')
        self.assertEqual(self.client.post(f'/applications/{app.pk}/accept/').status_code,404)
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get('/me/'),'Synthetic vacancy')
        for _ in range(2):
            self.assertEqual(self.client.post(f'/applications/{app.pk}/accept/').status_code,302)
        self.assertEqual(Agreement.objects.count(),1)
        self.client.force_login(self.worker.user)
        self.assertContains(self.client.get('/me/'),'Принят')
    def test_authoring_csrf_and_validation(self):
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.owner.user)
        data={'kind':'work','title':'Synthetic','description':'Terms','capacity':1,'publish_nonce':uuid4()}
        self.assertEqual(c.post('/listings/new/',data).status_code,403)
        self.assertEqual(c.get('/listings/new/').status_code,200)
        token=c.cookies['csrftoken'].value
        self.assertEqual(c.post('/listings/new/',data|{'capacity':0},HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertEqual(Listing.objects.count(),0)
        self.assertEqual(c.post('/listings/new/',data,HTTP_X_CSRFTOKEN=token).status_code,302)
