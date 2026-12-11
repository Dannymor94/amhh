from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from .models import Member
from .account import publish,workspace
from .services import apply

class UXReleaseTests(TransactionTestCase):
    def test_workspace_domain_filters_are_disjoint(self):
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_ux_release_'+n))
        a,b=member('a'),member('b')
        for kind,intent in [('work','hire'),('freelance','seek_service'),('learning','teach')]:
            l=publish(a.pk,{'kind':kind,'intent':intent,'title':'Synthetic '+kind,'description':'Terms','capacity':1})
            apply(l.pk,b.pk)
        for domain in ('work','freelance','learning'):
            owner=workspace(a.pk,domain)
            applicant=workspace(b.pk,domain)
            self.assertEqual([x['kind'] for x in owner['own']],[domain])
            self.assertEqual([x['listing__kind'] for x in owner['incoming']],[domain])
            self.assertEqual([x['listing__kind'] for x in applicant['outgoing']],[domain])
        self.assertEqual(len(workspace(a.pk)['incoming']),3)
        self.client.force_login(a.user)
        self.assertContains(self.client.get('/?kind=freelance'),'Фриланс и услуги')
        self.assertContains(self.client.get('/me/?domain=work'),'Отклики и сотрудничество')
        self.assertNotContains(self.client.get('/me/?domain=work'),'Synthetic freelance')

    def test_separate_personal_pages_and_message_scope(self):
        from .models import Profile,Listing
        from .services import accept
        from .negotiation import send
        from uuid import uuid4
        def member(n,role='member'):
            return Member.objects.create(active=True,unit=1,role=role,user=get_user_model().objects.create_user(username='synthetic_sections_'+n))
        a,b,c=member('a'),member('b'),member('c','central_admin')
        Profile.objects.create(member=a,headline='Employer',display_name='Имя владельца',discoverable=False)
        listing=publish(a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        app=apply(listing.pk,b.pk)
        send(b.pk,app.pk,uuid4(),'PRIVATE')
        self.client.force_login(a.user)
        response=self.client.get('/me/replies/')
        self.assertContains(response,'<h1>Отклики</h1>')
        self.assertContains(response,'id="incoming"')
        self.assertNotContains(response,'id="publications"')
        self.assertNotContains(response,'id="agreements"')
        self.assertContains(response,'Имя владельца')
        self.assertNotContains(response,'synthetic_sections_a')
        self.assertContains(self.client.get('/me/publications/'),'id="vacancies"')
        self.assertNotContains(self.client.get('/me/publications/'),'id="incoming"')
        self.assertNotContains(self.client.get('/me/cooperation/'),'id="incoming"')
        self.assertContains(self.client.get('/messages/'),f'/applications/{app.pk}/conversation/')
        self.assertContains(self.client.get('/messages/'),'PRIVATE')
        self.client.force_login(b.user)
        self.assertContains(self.client.get('/me/replies/?tab=outgoing'),'id="outgoing"')
        self.assertNotContains(self.client.get('/me/replies/?tab=outgoing'),'id="incoming"')
        self.assertContains(self.client.get('/messages/'),'Synthetic vacancy')
        Listing.objects.filter(pk=listing.pk).update(moderation_hidden=True,title='HIDDEN')
        self.assertNotContains(self.client.get('/messages/'),'HIDDEN')
        Listing.objects.filter(pk=listing.pk).update(moderation_hidden=False)
        agreement=accept(app.pk,a.pk)
        self.assertContains(self.client.get('/messages/'),f'/agreements/{agreement.pk}/thread/')
        self.client.force_login(c.user)
        self.assertNotContains(self.client.get('/messages/'),'HIDDEN')
        self.assertNotContains(self.client.get('/messages/'),f'/agreements/{agreement.pk}/thread/')
        self.client.logout()
        self.assertEqual(self.client.get('/messages/').status_code,404)

    def test_canonical_replies_preserve_context_after_post(self):
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_canonical_'+n))
        a,b=member('a'),member('b')
        listing=publish(a.pk,{'kind':'freelance','intent':'seek_service','title':'Synthetic order','description':'Terms','capacity':1})
        app=apply(listing.pk,b.pk)
        self.client.force_login(b.user)
        response=self.client.post(f'/applications/{app.pk}/decision/',{'action':'withdraw','return_to':'outgoing','personal_section':'replies','domain':'freelance','outgoing_page':'1'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(response.url,'/me/replies/?domain=freelance&tab=outgoing&outgoing=1#outgoing')
        self.assertContains(self.client.get(response.url.split('#')[0]),'Отозван')
        other=publish(a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        incoming=apply(other.pk,b.pk)
        self.client.force_login(a.user)
        response=self.client.post(f'/applications/{incoming.pk}/decision/',{'action':'reject','return_to':'replies','domain':'work'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(response.url,'/me/replies/?domain=work')
        self.assertContains(self.client.get(response.url),'Отклонён')

    def test_fixed_compensation_form_normalizes_without_schema_change(self):
        from .account import VacancyForm, publication_payload
        from uuid import uuid4
        base={'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1,'publish_nonce':uuid4(),'pay_mode':'fixed','pay_unit':'month','pay_min':75000}
        form=VacancyForm(base)
        self.assertTrue(form.is_valid(),form.errors)
        payload,_=publication_payload(form.cleaned_data)
        self.assertEqual((payload['pay_mode'],payload['pay_min'],payload['pay_max']),('range',75000,75000))
        for extra in ({'pay_max':80000},{'pay_min':0},{'pay_unit':'unspecified'},{'pay_mode':'unspecified'}):
            invalid=VacancyForm(base|extra)
            self.assertFalse(invalid.is_valid(),extra)

    def test_fixed_compensation_preview_publish_and_edit_without_js(self):
        from .models import Listing
        from uuid import uuid4
        owner=Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_fixed_owner'))
        self.client.force_login(owner.user)
        url='/listings/new/?intent=hire'
        data={'kind':'work','intent':'hire','title':'Synthetic fixed vacancy','description':'Terms','capacity':1,'publish_nonce':uuid4(),'pay_mode':'fixed','pay_unit':'month','pay_min':75000}
        preview=self.client.post(url,data|{'action':'preview'})
        self.assertContains(preview,'75 000 ₽ за месяц')
        self.assertFalse(Listing.objects.filter(owner=owner).exists())
        self.assertEqual(preview.context['form']['pay_mode'].value(),'fixed')
        self.assertContains(self.client.post(url,data|{'action':'edit'}),'Synthetic fixed vacancy')
        self.assertEqual(self.client.post(url,data|{'action':'publish'}).status_code,302)
        listing=Listing.objects.get(owner=owner)
        self.assertEqual((listing.pay_mode,listing.pay_min,listing.pay_max),('range',75000,75000))
        edit_url=f'/listings/{listing.pk}/edit/'
        edit=self.client.get(edit_url)
        self.assertEqual(edit.context['form']['pay_mode'].value(),'fixed')
        self.assertIsNone(edit.context['form']['pay_max'].value())
        edited={k:v for k,v in data.items() if k not in ('kind','intent','publish_nonce')}
        response=self.client.post(edit_url,edited|{'revision':listing.revision,'pay_min':80000})
        self.assertEqual(response.status_code,302)
        listing.refresh_from_db()
        self.assertEqual((listing.pay_mode,listing.pay_min,listing.pay_max),('range',80000,80000))

    def test_chat_identity_and_unread_notification_scope(self):
        from .models import Profile,ContactBlock,Notification
        from .negotiation import send
        from .services import accept
        from .conversations import send as send_later
        from uuid import uuid4
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_chat_'+n))
        a,b,c=member('a'),member('b'),member('c')
        Profile.objects.create(member=b,headline='Synthetic specialist',display_name='Visible chat partner',discoverable=True)
        listing=publish(a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        app=apply(listing.pk,b.pk)
        send(b.pk,app.pk,uuid4(),'PRIVATE CHAT BODY')
        self.client.force_login(a.user)
        response=self.client.get('/messages/')
        self.assertContains(response,'Visible chat partner')
        self.assertContains(response,'Новые сообщения')
        self.assertContains(response,'PRIVATE CHAT BODY')
        self.assertContains(self.client.get(f'/applications/{app.pk}/conversation/'),'Visible chat partner')
        Notification.objects.filter(member=a,kind='application_message').update(read_at=__import__('django.utils.timezone',fromlist=['now']).now())
        self.assertNotContains(self.client.get('/messages/'),'Новые сообщения')
        agreement=accept(app.pk,a.pk)
        send_later(agreement.pk,b.pk,uuid4(),'LATER PRIVATE BODY')
        self.assertContains(self.client.get('/messages/'),'Новые сообщения')
        self.assertContains(self.client.get('/messages/'),'LATER PRIVATE BODY')
        self.assertNotContains(self.client.get('/messages/'),'PRIVATE CHAT BODY')
        self.assertContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),'Visible chat partner')
        ContactBlock.objects.create(owner=b,target=a)
        self.assertNotContains(self.client.get('/messages/'),'LATER PRIVATE BODY')
        self.assertNotContains(self.client.get('/messages/'),'Visible chat partner')
        self.assertNotContains(self.client.get(f'/agreements/{agreement.pk}/thread/'),'Visible chat partner')
        self.client.force_login(c.user)
        self.assertNotContains(self.client.get('/messages/'),'Новые сообщения')
        self.assertEqual(self.client.get(f'/agreements/{agreement.pk}/thread/').status_code,404)

    def test_chat_preview_is_bounded_escaped_and_private(self):
        from .negotiation import send
        from .models import Listing
        from uuid import uuid4
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_preview_'+n))
        a,b,c=member('a'),member('b'),member('c')
        listing=publish(a.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','capacity':1})
        app=apply(listing.pk,b.pk)
        send(a.pk,app.pk,uuid4(),'<script>'+('X'*140)+'SECRET TAIL')
        self.client.force_login(b.user)
        response=self.client.get('/messages/')
        self.assertContains(response,'&lt;script&gt;')
        self.assertNotContains(response,'<script>'+('X'*10))
        self.assertNotContains(response,'SECRET TAIL')
        self.assertEqual(len(response.context['rows'][0]['preview']),121)
        Listing.objects.filter(pk=listing.pk).update(moderation_hidden=True)
        self.assertNotContains(self.client.get('/messages/'),'&lt;script&gt;')
        self.client.force_login(c.user)
        self.assertNotContains(self.client.get('/messages/'),'&lt;script&gt;')


    def test_candidate_directory_explicit_availability(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import Profile,Listing
        from .search import discover
        def member(n):
            return Member.objects.create(active=True,unit=1,user=get_user_model().objects.create_user(username='synthetic_directory_'+n))
        actor=member('viewer')
        ordinary,available,seeking,hidden,expired=[member(n) for n in ('ordinary','available','seeking','hidden','expired')]
        now=timezone.now()
        profiles={}
        for m in (ordinary,available,seeking,hidden,expired):
            profiles[m.pk]=Profile.objects.create(member=m,headline='Synthetic specialist',discoverable=m!=hidden,open_until=now+timedelta(days=1) if m in (available,hidden) else now-timedelta(days=1))
        listing=publish(seeking.pk,{'kind':'work','intent':'seek_job','title':'Synthetic search','description':'Terms','capacity':1})
        expected={profiles[available.pk].pk,profiles[seeking.pk].pk}
        self.assertEqual({p['id'] for p in discover(actor.pk,kind='candidates')['profiles']},expected)
        self.assertIn(profiles[ordinary.pk].pk,{p['id'] for p in discover(actor.pk,kind='people')['profiles']})
        Listing.objects.filter(pk=listing.pk).update(expires_at=now-timedelta(seconds=1))
        self.assertEqual({p['id'] for p in discover(actor.pk,kind='candidates')['profiles']},{profiles[available.pk].pk})
