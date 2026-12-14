from datetime import timedelta
import uuid
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase, Client
from django.utils import timezone
from .models import Member,Listing,Message,Review
from .services import apply,accept,confirm
from .conversations import send,review,thread
from .services import Rejected

class ConversationTests(TransactionTestCase):
    def setUp(self):
        U=get_user_model()
        self.a=Member.objects.create(active=True,unit=1,user=U.objects.create_user(username='synthetic_a'))
        self.b=Member.objects.create(active=True,unit=2,user=U.objects.create_user(username='synthetic_b'))
        self.c=Member.objects.create(active=True,unit=2,role='central_admin',user=U.objects.create_user(username='synthetic_c'))
        listing=Listing.objects.create(owner=self.a,expires_at=timezone.now()+timedelta(days=1))
        self.agreement=accept(apply(listing.pk,self.b.pk).pk,self.a.pk)
        self.url=f'/agreements/{self.agreement.pk}/'
    def test_message_scoped_and_idempotent(self):
        nonce=uuid.uuid4()
        self.client.force_login(self.a.user)
        for _ in range(2):
            self.assertEqual(self.client.post(self.url+'messages/',{'nonce':nonce,'body':'<script>PRIVATE-SYNTHETIC</script>'}).status_code,302)
        self.assertEqual(Message.objects.count(),1)
        self.client.force_login(self.b.user)
        page=self.client.get(self.url+'thread/')
        self.assertContains(page,'&lt;script&gt;PRIVATE-SYNTHETIC&lt;/script&gt;')
        self.assertNotContains(page,'<script>PRIVATE-SYNTHETIC</script>')
        self.client.force_login(self.c.user)
        self.assertEqual(self.client.get(self.url+'thread/').status_code,404)
        self.assertEqual(self.client.post(self.url+'messages/',{'nonce':uuid.uuid4(),'body':'unauthorized'}).status_code,404)
        self.b.active=False
        self.b.save()
        self.client.force_login(self.b.user)
        self.assertEqual(self.client.get(self.url+'thread/').status_code,404)
    def test_reviews_only_after_completion_and_reciprocal_visibility(self):
        pk=self.agreement.pk
        with self.assertRaises(Rejected): review(pk,self.a.pk,5,'private first')
        confirm(pk,self.a.pk,1)
        confirm(pk,self.b.pk,1)
        review(pk,self.a.pk,5,'private first')
        review(pk,self.a.pk,5,'private first')
        self.assertEqual(Review.objects.count(),1)
        self.assertEqual(thread(pk,self.b.pk)['reviews'],[])
        with self.assertRaises(Rejected): review(pk,self.c.pk,5,'outsider')
        review(pk,self.b.pk,4,'second')
        self.assertEqual(len(thread(pk,self.a.pk)['reviews']),2)
        with self.assertRaises(Rejected): review(pk,self.a.pk,1,'changed')
    def test_thread_write_csrf(self):
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.a.user)
        self.assertEqual(c.get(self.url+'thread/').status_code,200)
        data={'nonce':uuid.uuid4(),'body':'synthetic'}
        self.assertEqual(c.post(self.url+'messages/',data).status_code,403)
        self.assertEqual(c.post(self.url+'messages/',data,HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value).status_code,302)

    def test_distinct_message_and_review_field_ids(self):
        pk=self.agreement.pk
        confirm(pk,self.a.pk,1)
        confirm(pk,self.b.pk,1)
        self.client.force_login(self.a.user)
        response=self.client.get(self.url+'thread/')
        self.assertContains(response,'id="id_body"',count=1)
        self.assertContains(response,'id="id_review_body"',count=1)
        self.assertContains(response,'for="id_review_body"',count=1)
        self.assertEqual(self.client.post(self.url+'review/',{'score':5,'body':'Synthetic review'}).status_code,302)
        self.assertEqual(Review.objects.get().body,'Synthetic review')

    def test_chat_feedback_preserves_only_authorized_failed_draft(self):
        from django.urls import reverse
        self.client.force_login(self.a.user)
        path=reverse('message_send',args=[self.agreement.pk])
        thread_url=reverse('thread',args=[self.agreement.pk])
        nonce=uuid.uuid4()
        self.assertEqual(self.client.post(path,{'nonce':nonce,'body':'Synthetic first'}).url,thread_url+'#chat-end')
        r=self.client.post(path,{'nonce':nonce,'body':'Synthetic unsent <draft>'})
        self.assertEqual(r.status_code,409)
        self.assertContains(r,'Сообщение не отправлено.',status_code=409)
        self.assertContains(r,'Synthetic unsent &lt;draft&gt;',status_code=409)
        self.assertEqual(Message.objects.count(),1)
        self.assertContains(self.client.get(thread_url),'id="chat-end"')
        self.assertNotContains(self.client.get(thread_url),'Synthetic unsent')
        self.assertNotEqual(str(r.context['message_form']['nonce'].value()),str(nonce))
        self.assertContains(r,'Предыдущая отправка уже сохранена',status_code=409)
        fresh=r.context['message_form']['nonce'].value()
        self.assertEqual(self.client.post(path,{'nonce':fresh,'body':'Synthetic unsent <draft>'}).status_code,302)
        self.assertEqual(Message.objects.count(),2)
        self.b.active=False;self.b.save(update_fields=['active'])
        r=self.client.post(path,{'nonce':uuid.uuid4(),'body':'Synthetic closed draft'})
        self.assertContains(r,'Synthetic closed draft',status_code=409)
        self.assertNotContains(r,'data-unsaved-guard data-chat-composer method=',status_code=409)
        self.assertEqual(Message.objects.count(),2)
        self.client.force_login(self.c.user)
        self.assertNotContains(self.client.post(path,{'nonce':uuid.uuid4(),'body':'Synthetic unauthorized draft'}),'Synthetic unauthorized draft',status_code=404)
