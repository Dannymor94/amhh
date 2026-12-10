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

    def test_vacancy_preview_roundtrip_and_scoped_replies(self):
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.owner.user)
        url='/listings/new/?intent=hire'
        self.assertContains(c.get(url),'Создать вакансию')
        token=c.cookies['csrftoken'].value
        data={'kind':'work','intent':'hire','title':'Synthetic vacancy preview','description':'Tasks and requirements','capacity':1,'format':'remote','skills':'Python, SQL','pay_mode':'range','pay_unit':'month','pay_min':80000,'pay_max':120000,'publish_nonce':uuid4()}
        self.assertEqual(c.post(url,data|{'action':'preview'}).status_code,403)
        preview=c.post(url,data|{'action':'preview'},HTTP_X_CSRFTOKEN=token)
        self.assertContains(preview,'Предпросмотр вакансии')
        self.assertContains(preview,'80 000–120 000 ₽ за месяц')
        self.assertEqual(Listing.objects.count(),0)
        self.assertContains(c.post(url,data|{'action':'edit'},HTTP_X_CSRFTOKEN=token),'Synthetic vacancy preview')
        invalid=c.post(url,data|{'action':'preview','pay_max':1},HTTP_X_CSRFTOKEN=token)
        self.assertTrue(invalid.context['form'].errors)
        self.assertEqual(Listing.objects.count(),0)
        wrong=c.post(url,data|{'intent':'seek_job','action':'publish'},HTTP_X_CSRFTOKEN=token)
        self.assertTrue(wrong.context['form'].errors)
        self.assertEqual(Listing.objects.count(),0)
        for _ in range(2):
            self.assertEqual(c.post(url,data|{'action':'publish'},HTTP_X_CSRFTOKEN=token).status_code,302)
        l=Listing.objects.get()
        self.assertEqual((l.owner_id,l.intent,l.pay_min,l.pay_max),(self.owner.pk,'hire',80000,120000))
        self.client.force_login(self.worker.user)
        self.assertEqual(self.client.post(f'/listings/{l.pk}/apply/').status_code,302)
        self.assertEqual(self.client.get(f'/me/?vacancy={l.pk}').status_code,404)
        self.client.force_login(self.owner.user)
        page=self.client.get(f'/me/?vacancy={l.pk}')
        self.assertContains(page,'Отклики на вакансию')
        self.assertEqual(len(page.context['incoming']),1)
        self.assertEqual(page.context['vacancies'][0]['pending_count'],1)
        self.assertEqual(self.client.get('/me/?vacancy=99999999999999999999').status_code,404)
        self.assertEqual(self.client.get('/me/?vacancy=9999999').status_code,404)
        self.assertEqual(self.client.post(f'/applications/{Application.objects.get().pk}/accept/').status_code,302)
        page=self.client.get(f'/me/?vacancy={l.pk}')
        self.assertEqual(len(page.context['incoming']),0)
        self.assertEqual(len(page.context['incoming_history']),1)
        self.assertEqual(page.context['vacancies'][0]['ongoing_count'],1)

    def test_vacancy_context_decisions_and_profiles(self):
        from .account import publish
        from .services import apply, accept
        from django.urls import reverse
        a=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Vacancy A','description':'Terms','capacity':2})
        b=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Vacancy B','description':'Terms','capacity':1})
        visible=Profile.objects.create(member=self.worker,headline='Visible candidate',discoverable=True)
        Profile.objects.create(member=self.other,headline='Private candidate',discoverable=False)
        app=apply(a.pk,self.worker.pk)
        hidden=apply(a.pk,self.other.pk)
        other_app=apply(b.pk,self.worker.pk)
        other_agreement=accept(other_app.pk,self.owner.pk)
        url=f'/me/?domain=work&vacancy={a.pk}'
        self.client.force_login(self.owner.user)
        page=self.client.get(url)
        self.assertContains(page,'Visible candidate')
        self.assertContains(page,reverse('profile_detail',args=[visible.pk]))
        self.assertNotContains(page,'Private candidate')
        self.assertEqual(len(page.context['incoming']),2)
        self.assertEqual(page.context['ongoing'],[])
        visible.moderation_hidden=True
        visible.save(update_fields=['moderation_hidden'])
        self.assertNotContains(self.client.get(url),'Visible candidate')
        visible.moderation_hidden=False
        visible.save(update_fields=['moderation_hidden'])
        response=self.client.post(f'/applications/{app.pk}/accept/',{'content_revision':0,'return_to':'vacancy','vacancy':b.pk})
        self.assertEqual(response.status_code,302)
        self.assertEqual(response.url,url+'#incoming')
        page=self.client.get(url)
        self.assertEqual(len(page.context['ongoing']),1)
        self.assertNotEqual(page.context['ongoing'][0]['id'],other_agreement.pk)
        self.assertContains(page,'Открыть договорённость')
        response=self.client.post(f'/applications/{hidden.pk}/decision/',{'action':'reject','return_to':'vacancy'})
        self.assertEqual(response.url,url+'#incoming')
        page=self.client.get(url)
        self.assertEqual(page.context['incoming'],[])
        self.assertEqual({row['status'] for row in page.context['incoming_history']},{'accepted','rejected'})
        self.client.force_login(self.worker.user)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(self.client.post(f'/applications/{hidden.pk}/decision/',{'action':'reject','return_to':'vacancy'}).status_code,404)

    def test_vacancy_lifecycle_context_and_guards(self):
        from .account import publish
        from .services import apply, accept
        from django.utils import timezone
        from datetime import timedelta
        from django.urls import reverse
        draft=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Draft vacancy','description':'Terms','capacity':2},draft=True)
        other=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Full vacancy','description':'Terms','capacity':1})
        completed=accept(apply(other.pk,self.worker.pk).pk,self.owner.pk)
        hidden=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Hidden vacancy','description':'Terms','capacity':1},draft=True)
        Listing.objects.filter(pk=hidden.pk).update(moderation_hidden=True)
        c=Client(enforce_csrf_checks=True)
        c.force_login(self.owner.user)
        page=c.get('/me/?domain=work')
        rows={v['id']:v for v in page.context['vacancies']}
        self.assertEqual(rows[other.pk]['free'],0)
        self.assertEqual(rows[draft.pk]['free'],2)
        token=c.cookies['csrftoken'].value
        def action(listing,verb,revision=None,**extra):
            return c.post(reverse('listing_transition',args=[listing.pk]),{'revision':listing.revision if revision is None else revision,'action':verb,'return_to':'vacancies','vacancy_page':'1'}|extra,HTTP_X_CSRFTOKEN=token)
        dest=f'/me/?domain=work&vacancies=1#vacancy-{draft.pk}'
        url=reverse('listing_detail',args=[draft.pk])
        self.client.force_login(self.worker.user)
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(c.post(reverse('listing_transition',args=[draft.pk]),{'revision':draft.revision,'action':'publish'}).status_code,403)
        self.assertEqual(action(hidden,'publish').status_code,404)
        self.assertEqual(action(other,'renew').status_code,404)
        old=draft.revision
        self.assertEqual(action(draft,'publish').url,dest)
        draft.refresh_from_db()
        self.assertEqual(draft.status,'active')
        self.assertEqual(self.client.get(url).status_code,200)
        self.assertEqual(action(draft,'archive',revision=old).status_code,404)
        application=apply(draft.pk,self.worker.pk)
        agreement=accept(application.pk,self.owner.pk)
        self.assertEqual(action(draft,'archive').url,dest)
        draft.refresh_from_db()
        self.assertEqual(draft.status,'archived')
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertEqual(action(draft,'renew',vacancy_page='https://invalid.example').url,dest)
        draft.refresh_from_db()
        self.assertEqual(draft.status,'active')
        self.assertEqual(self.client.get(url).status_code,200)
        Listing.objects.filter(pk=draft.pk).update(expires_at=timezone.now()-timedelta(days=1))
        self.assertEqual(action(draft,'renew').url,dest)
        draft.refresh_from_db()
        self.assertGreater(draft.expires_at,timezone.now())
        agreement.refresh_from_db()
        completed.refresh_from_db()
        self.assertEqual(agreement.status,'active')
        self.assertEqual(completed.status,'active')
        self.assertEqual(Agreement.objects.count(),2)
        self.assertEqual(self.client.post(reverse('listing_transition',args=[draft.pk]),{'revision':draft.revision,'action':'archive','return_to':'vacancies'}).status_code,404)

    def test_jobseeker_publication_and_reply_tracking(self):
        from .account import publish
        from .services import apply, accept
        from .lifecycle import transition
        self.client.force_login(self.worker.user)
        url='/listings/new/?intent=seek_job'
        self.assertContains(self.client.get(url),'Желаемая должность')
        data={'kind':'work','intent':'seek_job','title':'Synthetic job search','description':'Experience','capacity':1,'publish_nonce':uuid4()}
        self.assertEqual(self.client.post(url,data|{'intent':'hire'}).status_code,200)
        self.assertEqual(Listing.objects.count(),0)
        self.assertEqual(self.client.post(url,data).status_code,302)
        own=Listing.objects.get()
        self.assertEqual((own.owner_id,own.intent),(self.worker.pk,'seek_job'))
        self.assertFalse(Profile.objects.filter(member=self.worker).exists())
        a=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Accepted vacancy','description':'Terms','capacity':1})
        b=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Archived vacancy','description':'Terms','capacity':1})
        agreement=accept(apply(a.pk,self.worker.pk).pk,self.owner.pk)
        pending=apply(b.pk,self.worker.pk)
        transition(self.owner.pk,b.pk,b.revision,'archive')
        page=self.client.get('/me/?domain=work&outgoing=1')
        rows={r['listing_id']:r for r in page.context['outgoing']}
        self.assertEqual(rows[a.pk]['agreement__id'],agreement.pk)
        self.assertFalse(rows[b.pk]['listing_visible'])
        self.assertContains(page,'Публикация недоступна')
        self.assertContains(page,'Открыть договорённость')
        self.assertNotContains(page,f'href="/listings/{b.pk}/"')
        response=self.client.post(f'/applications/{pending.pk}/decision/',{'action':'withdraw','return_to':'outgoing','domain':'work','outgoing_page':'1'})
        self.assertEqual(response.url,'/me/?domain=work&outgoing=1#outgoing')
        pending.refresh_from_db()
        self.assertEqual(pending.status,'withdrawn')
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.post(f'/applications/{pending.pk}/decision/',{'action':'withdraw','return_to':'outgoing'}).status_code,404)

    def test_freelance_context_and_scoped_decisions(self):
        from .account import publish
        from .services import apply
        self.client.force_login(self.owner.user)
        url='/listings/new/?intent=seek_service'
        self.assertContains(self.client.get(url),'Название заказа')
        data={'kind':'freelance','intent':'seek_service','title':'Synthetic order','description':'Result','capacity':1,'publish_nonce':uuid4()}
        self.assertEqual(self.client.post(url,data|{'intent':'offer_service'}).status_code,200)
        self.assertEqual(Listing.objects.count(),0)
        self.assertEqual(self.client.post(url,data).status_code,302)
        order=Listing.objects.get()
        offer=publish(self.worker.pk,{'kind':'freelance','intent':'offer_service','title':'Synthetic service','description':'Terms','capacity':1})
        vacancy=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Other vacancy','description':'Terms','capacity':1})
        app=apply(order.pk,self.worker.pk)
        other=apply(vacancy.pk,self.worker.pk)
        target=f'/me/?domain=freelance&freelance={order.pk}'
        page=self.client.get(target)
        self.assertEqual([r['id'] for r in page.context['incoming']],[app.pk])
        self.assertEqual(self.client.get(f'/me/?freelance={offer.pk}').status_code,404)
        self.assertEqual(self.client.get(f'/me/?freelance={vacancy.pk}').status_code,404)
        self.assertEqual(self.client.get(f'/me/?freelance={order.pk}&vacancy={vacancy.pk}').status_code,404)
        self.assertEqual(self.client.post(f'/applications/{app.pk}/accept/',{'content_revision':0,'return_to':'freelance'}).url,target+'#incoming')
        page=self.client.get(target)
        self.assertEqual(len(page.context['ongoing']),1)
        self.assertEqual(page.context['incoming_history'][0]['status'],'accepted')
        self.assertEqual(Agreement.objects.get().owner_role,'client')
        self.assertEqual(Agreement.objects.get().applicant_role,'provider')
        self.client.force_login(self.worker.user)
        self.assertEqual(self.client.get(target).status_code,404)
        page=self.client.get('/me/?domain=freelance&outgoing=1')
        self.assertEqual([r['id'] for r in page.context['outgoing']],[app.pk])
        self.assertContains(page,'Открыть договорённость')
        other.refresh_from_db()
        self.assertEqual(other.status,'pending')

    def test_learning_context_and_reverse_service(self):
        from .account import publish
        from .services import apply,accept
        self.client.force_login(self.owner.user)
        url='/listings/new/?intent=seek_learning'
        self.assertContains(self.client.get(url),'Чему хочу научиться')
        data={'kind':'learning','intent':'seek_learning','title':'Synthetic learning need','description':'Goal','capacity':1,'format':'course','publish_nonce':uuid4()}
        self.assertEqual(self.client.post(url,data|{'intent':'teach'}).status_code,200)
        self.assertEqual(Listing.objects.count(),0)
        self.assertEqual(self.client.post(url,data).status_code,302)
        request=Listing.objects.get()
        self.assertEqual(request.intent,'seek_learning')
        self.assertContains(self.client.get(f'/listings/{request.pk}/edit/'),'Редактировать запрос на обучение')
        url='/listings/new/?intent=teach'
        self.assertContains(self.client.get(url),'Название обучения')
        self.assertEqual(self.client.post(url,data|{'intent':'teach','title':'Synthetic teaching','publish_nonce':uuid4()}).status_code,302)
        self.assertEqual(Listing.objects.filter(intent='teach').count(),1)
        offer=publish(self.worker.pk,{'kind':'freelance','intent':'offer_service','title':'Reverse synthetic service','description':'Terms','capacity':1})
        app=apply(offer.pk,self.owner.pk)
        self.client.force_login(self.worker.user)
        dest=f'/me/?domain=freelance&freelance={offer.pk}#incoming'
        self.assertEqual(self.client.post(f'/applications/{app.pk}/accept/',{'content_revision':0,'return_to':'freelance'}).url,dest)
        agreement=Agreement.objects.get(application=app)
        self.assertEqual((agreement.owner_role,agreement.applicant_role),('provider','client'))

    def test_unified_remaining_publication_scopes(self):
        from .account import publish
        from .services import apply
        self.client.force_login(self.owner.user)
        for intent,kind in [('seek_job','work'),('seek_learning','learning'),('teach','learning')]:
            listing=publish(self.owner.pk,{'kind':kind,'intent':intent,'title':'Unified '+intent,'description':'Terms','capacity':1})
            app=apply(listing.pk,self.worker.pk)
            scope=f'/me/?domain={kind}&publication={listing.pk}'
            self.assertContains(self.client.get(f'/listings/{listing.pk}/'),'Смотреть отклики')
            self.assertEqual([r['id'] for r in self.client.get(scope).context['incoming']],[app.pk])
            wrong='learning' if kind=='work' else 'work'
            self.assertEqual(self.client.get(f'/me/?domain={wrong}&publication={listing.pk}').status_code,404)
            self.assertEqual(self.client.get(scope+f'&freelance={listing.pk}').status_code,404)
            self.client.force_login(self.worker.user)
            self.assertEqual(self.client.get(scope).status_code,404)
            self.client.force_login(self.owner.user)
            response=self.client.post(f'/applications/{app.pk}/decision/',{'action':'reject','return_to':'publication'})
            self.assertEqual(response.url,scope+'#incoming')
            self.assertEqual(self.client.get(scope).context['incoming_history'][0]['status'],'rejected')

    def test_core_market_profile_and_employer_identity(self):
        from .account import publish
        from .services import apply
        self.client.force_login(self.owner.user)
        self.assertContains(self.client.get('/me/professional/'),'Мой профиль')
        self.assertEqual(self.client.post('/me/profile/',{'revision':0,'headline':'Designer','display_name':'Synthetic public name','education':'Synthetic education','portfolio':'Synthetic portfolio','work_format':'remote','skills':'Python'}).status_code,302)
        p=Profile.objects.get(member=self.owner)
        self.assertFalse(p.discoverable)
        l=publish(self.owner.pk,{'kind':'work','intent':'hire','title':'Synthetic vacancy','description':'Terms','company_name':'Synthetic employer','capacity':2})
        app=apply(l.pk,self.worker.pk)
        self.assertContains(self.client.get('/me/professional/'),'Synthetic education')
        self.client.force_login(self.worker.user)
        detail=self.client.get(f'/listings/{l.pk}/')
        self.assertContains(detail,'Synthetic employer')
        self.assertContains(detail,'Отклики: 1')
        self.assertNotContains(detail,'Synthetic public name')
        self.assertEqual(self.client.get(f'/profiles/{p.pk}/').status_code,404)
        self.assertContains(self.client.get('/?kind=work&q=Synthetic+employer'),'Synthetic employer')
        self.client.force_login(self.owner.user)
        self.assertEqual(self.client.post('/me/profile/',{'revision':p.revision,'headline':'Designer','display_name':'Synthetic public name','education':'Synthetic education','portfolio':'Synthetic portfolio','work_format':'remote','discoverable':'on'}).status_code,302)
        self.client.force_login(self.worker.user)
        self.assertContains(self.client.get(f'/profiles/{p.pk}/'),'Synthetic portfolio')
        self.assertContains(self.client.get(f'/listings/{l.pk}/'),'Synthetic public name')
        self.assertNotContains(self.client.get('/me/professional/'),'Synthetic education')
        self.owner.active=False;self.owner.save(update_fields=['active'])
        self.assertEqual(self.client.get(f'/listings/{l.pk}/').status_code,404)
        self.assertEqual(self.client.get(f'/profiles/{p.pk}/').status_code,404)
