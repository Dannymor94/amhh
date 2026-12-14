from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase,Client
from .models import Member,Profile,Listing,ApplicationMessage,Agreement,Notification,ContactBlock
from .account import publish
from .services import apply,accept,decide_application,Rejected
from .negotiation import send
from .privacy import export_section
from .privacy_minimize import schema

class NegotiationTests(TransactionTestCase):
    def setUp(self):
        def member(n,role='member'):
            return Member.objects.create(active=True,unit=1,role=role,user=get_user_model().objects.create_user(username='synthetic_neg_'+n))
        self.owner=member('owner')
        self.candidate=member('candidate')
        self.admin=member('admin','central_admin')
        self.listing=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        self.app=apply(self.listing.pk,self.candidate.pk,'Initial reply')
        self.url=f'/applications/{self.app.pk}/conversation/'
    def test_confirmed_early_chat_conflict_can_send_explicit_new_draft(self):
        self.client.force_login(self.owner.user)
        path=self.url+'send/'
        nonce=uuid4()
        self.assertEqual(self.client.post(path,{'nonce':nonce,'body':'Original synthetic text'}).status_code,302)
        response=self.client.post(path,{'nonce':nonce,'body':'Changed synthetic text'})
        self.assertContains(response,'Предыдущая отправка уже сохранена',status_code=409)
        self.assertEqual(ApplicationMessage.objects.count(),1)
        fresh=response.context['form']['nonce'].value()
        self.assertNotEqual(str(fresh),str(nonce))
        self.assertEqual(self.client.post(path,{'nonce':fresh,'body':'Changed synthetic text'}).status_code,302)
        self.assertEqual(ApplicationMessage.objects.count(),2)

    def test_scoped_chat_and_closed_history(self):
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get(self.url),'Initial reply')
        nonce=uuid4()
        for _ in range(2):
            self.assertEqual(self.client.post(self.url+'send/',{'nonce':nonce,'body':'<script>PRIVATE</script>'}).status_code,302)
        self.assertEqual(ApplicationMessage.objects.count(),1)
        self.assertEqual(Notification.objects.filter(kind='application_message').count(),1)
        self.assertFalse(Agreement.objects.exists())
        self.client.force_login(self.admin.user)
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.assertEqual(self.client.post(self.url+'send/',{'nonce':uuid4(),'body':'Unauthorized'}).status_code,404)
        self.client.force_login(self.candidate.user)
        self.assertContains(self.client.get(self.url),'&lt;script&gt;PRIVATE&lt;/script&gt;')
        self.assertContains(self.client.get('/inbox/'),'Открыть обсуждение отклика')
        self.assertEqual(self.client.post(self.url+'send/',{'nonce':uuid4(),'body':'Interview at 15:00?'}).status_code,302)
        agreement=accept(self.app.pk,self.owner.pk)
        self.assertContains(self.client.get(self.url),'Перейти к договорённости')
        self.assertContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),'Обсуждение до принятия отклика')
        with self.assertRaises(Rejected): send(self.candidate.pk,self.app.pk,uuid4(),'Closed')
        self.assertEqual(ApplicationMessage.objects.count(),2)
        own=export_section(self.candidate.user_id,'application_messages',0)['rows']
        self.assertEqual([x['body'] for x in own],['Interview at 15:00?'])
        self.assertNotIn('nonce',own[0])
        schema()

    def test_block_withdraw_moderation_and_csrf(self):
        c=Client(enforce_csrf_checks=True);c.force_login(self.candidate.user)
        self.assertEqual(c.post(self.url+'send/',{'nonce':uuid4(),'body':'No CSRF'}).status_code,403)
        ContactBlock.objects.create(owner=self.candidate,target=self.owner)
        with self.assertRaises(Rejected): send(self.owner.pk,self.app.pk,uuid4(),'Blocked')
        ContactBlock.objects.all().delete()
        Listing.objects.filter(pk=self.listing.pk).update(moderation_hidden=True,title='HIDDEN')
        self.client.force_login(self.candidate.user)
        self.assertNotContains(self.client.get(self.url),'HIDDEN')
        with self.assertRaises(Rejected): send(self.candidate.pk,self.app.pk,uuid4(),'Hidden')
        Listing.objects.filter(pk=self.listing.pk).update(moderation_hidden=False)
        decide_application(self.app.pk,self.candidate.pk,'withdraw')
        with self.assertRaises(Rejected): send(self.owner.pk,self.app.pk,uuid4(),'Withdrawn')
        self.assertFalse(ApplicationMessage.objects.exists())

    def test_all_domains_and_profile_export(self):
        for kind,intent in [('freelance','seek_service'),('learning','teach')]:
            listing=publish(self.owner.pk,{'kind':kind,'intent':intent,'title':'Synthetic','description':'Terms','capacity':1})
            app=apply(listing.pk,self.candidate.pk)
            send(self.candidate.pk,app.pk,uuid4(),'Question')
            self.assertFalse(Agreement.objects.filter(application=app).exists())
        Profile.objects.create(member=self.candidate,headline='Candidate',education='Education',portfolio='Portfolio',reputation_opt_in=True)
        data=export_section(self.candidate.user_id,'profile',0)['rows'][0]
        self.assertEqual(data['education'],'Education')
        self.assertEqual(data['portfolio'],'Portfolio')
        self.assertTrue(data['reputation_opt_in'])

    def test_combined_history_is_paginated_and_participant_scoped(self):
        from .models import Message
        from .conversations import send as send_later,thread
        for n in range(3):
            send(self.owner.pk,self.app.pk,uuid4(),f'Early {n}')
        agreement=accept(self.app.pk,self.owner.pk)
        for n in range(99):
            send_later(agreement.pk,self.candidate.pk,uuid4(),f'Later {n:03}')
        first=thread(agreement.pk,self.owner.pk,1)
        second=thread(agreement.pk,self.owner.pk,2)
        self.assertEqual(first['message_pager']['total'],2)
        self.assertEqual(len(first['messages']),100)
        self.assertEqual([x['body'] for x in second['messages']],['Early 0','Early 1'])
        self.assertEqual(first['messages'][0]['body'],'Early 2')
        self.assertEqual(first['messages'][-1]['body'],'Later 098')
        self.assertEqual(first['initial_reply'],'Initial reply')
        self.client.force_login(self.candidate.user)
        url=f'/agreements/{agreement.pk}/thread/'
        page=self.client.get(url)
        self.assertContains(page,'Early 2')
        self.assertContains(page,'Later 098')
        self.assertNotContains(page,'Early 0')
        self.assertContains(self.client.get(url+'?page=2'),'Early 0')
        self.assertEqual(ApplicationMessage.objects.filter(application=self.app).count(),3)
        self.assertEqual(Message.objects.filter(agreement=agreement).count(),99)
        self.client.force_login(self.admin.user)
        self.assertEqual(self.client.get(url).status_code,404)

    def test_chat_latest_anchor_and_failed_text_after_close(self):
        from django.urls import reverse
        self.client.force_login(self.owner.user)
        path=reverse('application_message_send',args=[self.app.pk])
        target=reverse('application_chat',args=[self.app.pk])
        self.assertEqual(self.client.post(path,{'nonce':uuid4(),'body':'Synthetic successful message'}).url,target+'#chat-end')
        self.assertContains(self.client.get(target),'href="#chat-end"')
        accept(self.app.pk,self.owner.pk)
        r=self.client.post(path,{'nonce':uuid4(),'body':'Synthetic unsent <draft>'})
        self.assertContains(r,'Synthetic unsent &lt;draft&gt;',status_code=409)
        self.assertNotContains(r,'data-unsaved-guard data-chat-composer method=',status_code=409)
        self.assertEqual(ApplicationMessage.objects.count(),1)
        self.client.force_login(self.admin.user)
        self.assertNotContains(self.client.post(path,{'nonce':uuid4(),'body':'Synthetic unauthorized draft'}),'Synthetic unauthorized draft',status_code=404)
