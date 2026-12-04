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
        self.assertEqual(self.client.post('/me/profile/',{'revision':0,'headline':'Инженер','skills':'Python, python, SQL','member':self.worker.pk}).status_code,302)
        p=Profile.objects.get()
        self.assertEqual(p.member_id,self.owner.pk)
        self.assertFalse(p.discoverable)
        self.assertEqual(p.skills.count(),2)
        self.assertEqual(self.client.post('/me/profile/',{'revision':1,'headline':'Инженер','discoverable':'on','skills':'Python'}).status_code,302)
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

    def test_profile_revision_conflict_keeps_data(self):
        self.client.force_login(self.owner.user)
        url='/me/profile/'
        first={'revision':0,'headline':'First','skills':'Python'}
        self.assertEqual(self.client.post(url,first).status_code,302)
        self.assertEqual(self.client.post(url,first|{'headline':'Stale create'}).status_code,409)
        self.assertEqual(self.client.post(url,{'revision':1,'headline':'Second','skills':'SQL'}).status_code,302)
        self.assertEqual(self.client.post(url,{'revision':1,'headline':'Stale update','skills':'Rust'}).status_code,409)
        p=Profile.objects.get(member=self.owner)
        self.assertEqual((p.revision,p.headline),(2,'Second'))
        self.assertEqual(list(p.skills.values_list('name',flat=True)),['sql'])
        self.assertEqual(self.client.post(url,{'headline':'No revision'}).status_code,200)
        p.refresh_from_db()
        self.assertEqual(p.revision,2)

    def test_password_change_requires_old_password_and_preserves_current_session(self):
        user=self.owner.user
        user.set_password('Synthetic-original!48')
        user.save()
        url='/account/password/'
        c=Client(enforce_csrf_checks=True)
        self.assertEqual(c.get(url).status_code,302)
        c.force_login(user)
        other=Client()
        other.force_login(user)
        self.assertEqual(c.get(url).status_code,200)
        data={'old_password':'Synthetic-original!48','new_password1':'Cobalt!River7-921','new_password2':'Cobalt!River7-921'}
        self.assertEqual(c.post(url,data).status_code,403)
        token=c.cookies['csrftoken'].value
        self.assertEqual(c.post(url,data|{'old_password':'wrong'},HTTP_X_CSRFTOKEN=token).status_code,200)
        user.refresh_from_db()
        self.assertTrue(user.check_password('Synthetic-original!48'))
        response=c.post(url,data,HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code,302,response.context['form'].errors.as_json() if response.context else '')
        user.refresh_from_db()
        self.assertTrue(user.check_password('Cobalt!River7-921'))
        self.assertEqual(c.get('/me/').status_code,200)
        self.assertEqual(other.get('/me/').status_code,404)
