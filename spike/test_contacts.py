from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member,Profile,ContactRequest
from .contacts import send_request,decide
from .services import Rejected
from .privacy import export_section

class ContactTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_intro_a'))
        self.b=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_intro_b'))
        self.c=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_intro_c'))
        self.p=Profile.objects.create(member=self.b,headline='Specialist',experience='Synthetic experience',discoverable=True)
    def test_opt_in_and_private_reply(self):
        url=f'/profiles/{self.p.pk}/'
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get(url),'Synthetic experience')
        self.assertNotContains(self.client.get(url),'synthetic_intro_b')
        with self.assertRaises(Rejected): send_request(self.a.pk,self.p.pk,'Hello')
        self.p.contact_opt_in=True;self.p.save()
        row=send_request(self.a.pk,self.p.pk,'PRIVATE REQUEST')
        self.assertEqual(send_request(self.a.pk,self.p.pk,'PRIVATE REQUEST').pk,row.pk)
        with self.assertRaises(Rejected): send_request(self.a.pk,self.p.pk,'Spam')
        with self.assertRaises(Rejected): decide(self.c.pk,row.pk,'accept')
        with self.assertRaises(Rejected): decide(self.a.pk,row.pk,'accept')
        self.client.force_login(self.c.user)
        self.assertNotContains(self.client.get('/contacts/'),'PRIVATE REQUEST')
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get('/contacts/'),'PRIVATE REQUEST')
        self.assertEqual(self.client.post(f'/contacts/{row.pk}/action/',{'action':'accept','reply':'PRIVATE REPLY'}).status_code,302)
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/contacts/'),'PRIVATE REPLY')
        self.assertNotIn('PRIVATE REPLY',str(export_section(self.a.user_id,'contact_requests',0)))
        self.assertNotIn('PRIVATE REQUEST',str(export_section(self.b.user_id,'contact_replies',0)))
        with self.assertRaises(Rejected): send_request(self.a.pk,self.p.pk,'Again')
    def test_visibility_withdrawal(self):
        self.p.contact_opt_in=True;self.p.save()
        row=send_request(self.a.pk,self.p.pk,'Hello')
        self.p.discoverable=False;self.p.save()
        self.client.force_login(self.a.user)
        self.assertEqual(self.client.get(f'/profiles/{self.p.pk}/').status_code,404)
        with self.assertRaises(Rejected): decide(self.b.pk,row.pk,'accept')
        self.assertEqual(decide(self.a.pk,row.pk,'withdraw').status,'withdrawn')


    def test_contact_history_masks_identity_after_block(self):
        from .contacts import change_block
        self.p.contact_opt_in=True
        self.p.display_name='Synthetic visible counterpart'
        self.p.save()
        row=send_request(self.a.pk,self.p.pk,'Private introduction history')
        self.client.force_login(self.a.user)
        self.assertContains(self.client.get('/contacts/'),'Synthetic visible counterpart')
        change_block(self.b.pk,'contact',row.pk,'block')
        response=self.client.get('/contacts/')
        self.assertNotContains(response,'Synthetic visible counterpart')
        self.assertNotContains(response,f'Участник №{self.b.pk}')
        self.assertContains(response,'профиль недоступен')
        self.assertContains(response,'Private introduction history')
