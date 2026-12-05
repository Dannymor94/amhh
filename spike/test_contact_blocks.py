from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member,Profile,ContactBlock,Notification
from .contacts import send_request,change_block,decide
from .services import Rejected

class ContactBlockTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a,self.b,self.c=[Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_block_'+n)) for n in ('a','b','c')]
        self.pa=Profile.objects.create(member=self.a,headline='A',discoverable=True,contact_opt_in=True)
        self.pb=Profile.objects.create(member=self.b,headline='B',discoverable=True,contact_opt_in=True)
    def test_block_closes_pending_and_prevents_reverse_contact(self):
        request=send_request(self.a.pk,self.pb.pk,'Hello')
        notices=Notification.objects.count()
        change_block(self.b.pk,'contact',request.pk,'block')
        request.refresh_from_db()
        self.assertEqual(request.status,'declined')
        self.assertEqual(Notification.objects.count(),notices)
        with self.assertRaises(Rejected): send_request(self.b.pk,self.pa.pk,'Reverse')
        with self.assertRaises(Rejected): decide(self.b.pk,request.pk,'accept')
        with self.assertRaises(Rejected): change_block(self.c.pk,'contact',request.pk,'block')
        block=ContactBlock.objects.get()
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.post(f'/contacts/block/block/{block.pk}/',{'action':'unblock'}).status_code,404)
        self.assertNotContains(self.client.get('/contacts/blocks/'),f'Участник №{self.a.pk}')
        self.client.force_login(self.b.user)
        self.assertContains(self.client.get('/contacts/blocks/'),f'Участник №{self.a.pk}')
        change_block(self.b.pk,'block',block.pk,'unblock')
        self.assertEqual(send_request(self.b.pk,self.pa.pk,'Reverse').status,'pending')
    def test_preemptive_block_from_visible_profile(self):
        change_block(self.a.pk,'profile',self.pb.pk,'block')
        with self.assertRaises(Rejected): send_request(self.b.pk,self.pa.pk,'No')
        self.pb.discoverable=False;self.pb.save()
        with self.assertRaises(Rejected): change_block(self.c.pk,'profile',self.pb.pk,'block')
