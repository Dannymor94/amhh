from django.shortcuts import render, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_GET, require_POST
from .views import actor_id, denied
from .account import ProfileForm, ListingForm, VacancyForm, JobSearchForm, FreelanceForm, LearningListingForm, vacancy_fields, job_search_fields, freelance_fields, learning_fields, publication_payload, profile_initial, save_profile, publish, workspace, StaleProfile
from .services import accept, decide_application, Rejected
from .models import Application
from .ui_receipts import consume

@never_cache
@require_GET
def profile_home(request):
    actor=actor_id(request)
    if actor is None: return denied()
    from .professional import personal_profile
    try: data=personal_profile(actor)
    except Rejected: return denied()
    data['operation_receipt']=consume(request,actor,'profile_home')
    return render(request,'spike/professional.html',data)

@never_cache
@require_GET
def company_page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    from .professional import employer_page
    try: data=employer_page(actor,pk,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/company.html',data)

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def company_edit(request):
    actor=actor_id(request)
    if actor is None: return denied()
    from .professional import EmployerCardForm,employer_initial,save_employer_card
    try:
        form=EmployerCardForm(request.POST if request.method=='POST' else None,initial=employer_initial(actor))
        if request.method=='POST' and form.is_valid():
            try: person=save_employer_card(actor,form.cleaned_data)
            except StaleProfile:
                form.add_error(None,'Профиль изменён в другой сессии. Откройте свежую форму.')
                return render(request,'spike/company_editor.html',{'form':form},status=409)
            return redirect('company_page',pk=person.pk)
    except Rejected: return denied()
    return render(request,'spike/company_editor.html',{'form':form})

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def profile_edit(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        form=ProfileForm(request.POST if request.method=='POST' else None,initial=profile_initial(actor))
        if request.method=='POST' and form.is_valid():
            try: save_profile(actor,form.cleaned_data)
            except StaleProfile:
                form.add_error(None,'Профиль изменён в другой сессии. Откройте свежую форму и перенесите изменения вручную.')
                return render(request,'spike/editor.html',{'form':form,'heading':'Мой профиль'},status=409)
            return redirect('profile_home')
    except Rejected: return denied()
    return render(request,'spike/editor.html',{'form':form,'heading':'Мой профиль и резюме'})

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def listing_new(request):
    actor=actor_id(request)
    if actor is None: return denied()
    from .market_contract import INTENTS,FORMATS
    intent=request.GET.get('intent','')
    initial={'kind':INTENTS[intent][0],'intent':intent} if intent in INTENTS else {'kind':'work','intent':'hire'}
    fmt=request.GET.get('format','')
    if initial and fmt in FORMATS[initial['kind']]: initial['format']=fmt
    if request.method=='GET' and request.GET.get('copy'):
        from .account import listing_initial
        raw=request.GET['copy']
        if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or int(raw)>9223372036854775807: return denied()
        try: initial=listing_initial(actor,int(raw))
        except Rejected: return denied()
        if initial.pop('moderation_hidden',False): return denied()
        initial.pop('revision',None)

    contextual_intent=initial.get('intent') if request.method=='GET' and request.GET.get('copy') else intent
    vacancy=contextual_intent=='hire'
    if vacancy and request.method=='GET' and not request.GET.get('copy'):
        from .professional import employer_initial
        initial['company_name']=employer_initial(actor).get('employer_name','')
    job_search=contextual_intent=='seek_job'
    freelance_intent=contextual_intent if contextual_intent in {'seek_service','offer_service'} else ''
    learning_intent=contextual_intent if contextual_intent in {'seek_learning','teach'} else ''
    kwargs={'initial':initial}
    if freelance_intent: kwargs['freelance_intent']=freelance_intent
    if learning_intent: kwargs['learning_intent']=learning_intent
    form=(VacancyForm if vacancy else JobSearchForm if job_search else FreelanceForm if freelance_intent else LearningListingForm if learning_intent else ListingForm)(request.POST if request.method=='POST' else None,**kwargs)
    if request.method=='POST':
        action=request.POST.get('action','publish')
        form.allow_missing_city=action=='draft'
        if action not in ({'publish','draft','preview','edit'} if vacancy else {'publish','draft'}): return denied()
        if action!='edit' and form.is_valid():
            if action=='preview':
                from .market_metadata import label as compensation_label
                try: payload,skills=publication_payload(form.cleaned_data)
                except Rejected: form.add_error(None,'Проверьте параметры вакансии.')
                else:
                    preview=payload|{'skills':skills,'pay_label':compensation_label(payload),'format_label':dict(form.fields['format'].choices).get(payload['format'],'')}
                    return render(request,'spike/vacancy_preview.html',{'form':form,'preview':preview,'market_kind':'work'})
            else:
                try: listing=publish(actor,form.cleaned_data,draft=action=='draft')
                except Rejected:
                    form.add_error(None,'Не удалось опубликовать объявление: проверьте параметры, лимит или откройте новую форму.')
                else: return redirect('listing_detail',pk=listing.pk)
    if vacancy:
        return render(request,'spike/vacancy_editor.html',{'form':form,'heading':'Создать вакансию','market_kind':'work'})
    return render(request,'spike/editor.html',{'form':form,'heading':{'seek_service':'Создать заказ','offer_service':'Предложить услугу','seek_learning':'Запрос на обучение','teach':'Предложить обучение'}.get(freelance_intent or learning_intent,'Ищу работу — объявление' if job_search else 'Новое объявление'),'market_kind':form['kind'].value(),'listing_editor':True,'job_search':job_search,'freelance_intent':freelance_intent,'learning_intent':learning_intent})

@never_cache
@require_GET
def workspace_page(request,section='legacy'):
    actor=actor_id(request)
    if actor is None: return denied()
    pages={name:request.GET.get(name,1) for name in ('publications','vacancies','incoming','incoming_history','outgoing','agreements','finished')}
    ids={}
    for key in ('vacancy','freelance','publication'):
        raw=request.GET.get(key)
        if raw is not None:
            if not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 1<=int(raw)<=9223372036854775807: return denied()
            ids[key]=int(raw)
    if len(ids)>1 or (ids and section!='legacy'): return denied()
    tab=request.GET.get('tab','incoming')
    if section=='replies' and tab not in {'incoming','outgoing'}: return denied()
    domain='work' if 'vacancy' in ids else 'freelance' if 'freelance' in ids else request.GET.get('domain','all')
    try: data=workspace(actor,domain,pages,vacancy_id=ids.get('vacancy'),freelance_id=ids.get('freelance'),publication_id=ids.get('publication'),publication_only=section=='publications')
    except Rejected: return denied()
    return render(request,'spike/workspace.html',data|{'section':section,'reply_tab':tab})

@never_cache
@csrf_protect
@require_POST
def application_accept(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        raw=request.POST.get('content_revision','0')
        if not raw.isascii() or not raw.isdecimal() or len(raw)>19: return denied()
        agreement=accept(pk,actor,int(raw))
    except (Rejected,Application.DoesNotExist): return denied()
    if request.POST.get('return_to') in {'vacancy','freelance','publication'}:
        return publication_reply_redirect(actor,agreement.application.listing_id)
    if request.POST.get('return_to')=='replies':
        return redirect(reverse('my_replies')+'?domain='+reply_domain(request))
    return redirect('workspace')

def reply_domain(request):
    domain=request.POST.get('domain','all')
    return domain if domain in {'all','work','freelance','learning'} else 'all'

from .lifecycle import transition

@never_cache
@csrf_protect
@require_POST
def listing_transition(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        revision=int(request.POST.get('revision',''))
        if revision<0: raise ValueError()
        listing=transition(actor,pk,revision,request.POST.get('action'))
    except (ValueError,Rejected): return denied()
    if request.POST.get('return_to')=='vacancies' and listing.intent=='hire':
        # Only a validated local page number, never a caller-supplied redirect URL.
        page=request.POST.get('vacancy_page','1')
        if not page.isascii() or not page.isdecimal() or len(page)>9 or int(page)<1: page='1'
        return redirect(reverse('my_publications' if request.POST.get('personal_section')=='publications' else 'workspace')+f'?domain=work&vacancies={int(page)}#vacancy-{listing.pk}')
    if request.POST.get('personal_section')=='publications':
        return redirect(reverse('my_publications')+f'?domain={listing.kind}#publications')
    return redirect('workspace')

@never_cache
@csrf_protect
@require_POST
def application_decision(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        action=request.POST.get('action')
        app=decide_application(pk,actor,action)
    except (Rejected,Application.DoesNotExist): return denied()
    if action=='reject' and request.POST.get('return_to') in {'vacancy','freelance','publication'}:
        return publication_reply_redirect(actor,app.listing_id)
    if action=='withdraw' and request.POST.get('return_to')=='outgoing':
        domain=request.POST.get('domain','all')
        if domain not in {'all','work','freelance','learning'}: domain='all'
        page=request.POST.get('outgoing_page','1')
        if not page.isascii() or not page.isdecimal() or len(page)>9 or int(page)<1: page='1'
        if request.POST.get('personal_section')=='replies':
            return redirect(reverse('my_replies')+f'?domain={domain}&tab=outgoing&outgoing={int(page)}#outgoing')
        return redirect(reverse('workspace')+f'?domain={domain}&outgoing={int(page)}#outgoing')
    if action=='reject' and request.POST.get('return_to')=='replies':
        return redirect(reverse('my_replies')+'?domain='+reply_domain(request))
    return redirect('workspace')

def publication_reply_redirect(actor,listing_id):
    # Derive destination from the already-authorized application, never from a client URL or vacancy ID.
    from .models import Listing
    if Listing.objects.filter(pk=listing_id,owner_id=actor,kind='work',intent='hire').exists():
        return redirect(reverse('workspace')+f'?domain=work&vacancy={listing_id}#incoming')
    if Listing.objects.filter(pk=listing_id,owner_id=actor,kind='freelance').exists():
        return redirect(reverse('workspace')+f'?domain=freelance&freelance={listing_id}#incoming')
    kind=Listing.objects.filter(pk=listing_id,owner_id=actor,intent__in=['seek_job','seek_learning','teach']).values_list('kind',flat=True).first()
    if kind in {'work','learning'}:
        return redirect(reverse('workspace')+f'?domain={kind}&publication={listing_id}#incoming')
    return redirect('workspace')


@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def listing_edit(request,pk):
    from .account import ListingEditForm,listing_initial,update_listing
    actor=actor_id(request)
    if actor is None: return denied()
    try: initial=listing_initial(actor,pk)
    except Rejected: return denied()
    form=ListingEditForm(request.POST if request.method=='POST' else None,initial=initial)
    form.allow_missing_city=initial['status']=='draft'
    vacancy=initial['intent']=='hire'
    if vacancy: vacancy_fields(form)
    job_search=initial['intent']=='seek_job'
    if job_search: job_search_fields(form)
    freelance_intent=initial['intent'] if initial['kind']=='freelance' else ''
    if freelance_intent: freelance_fields(form,freelance_intent)
    learning_intent=initial['intent'] if initial['kind']=='learning' else ''
    if learning_intent: learning_fields(form,learning_intent)
    status=200
    if request.method=='POST' and form.is_valid():
        try: update_listing(actor,pk,form.cleaned_data)
        except Rejected:
            form.add_error(None,'Не удалось сохранить: объявление изменилось, связано с инициативой или принятой договорённостью. Проверьте актуальные данные.')
            status=409
        else: return redirect('listing_detail',pk=pk)
    if vacancy:
        return render(request,'spike/vacancy_editor.html',{'form':form,'heading':'Редактировать вакансию','market_kind':'work','editing_listing':True,'allow_missing_city':initial['status']=='draft'},status=status)
    return render(request,'spike/editor.html',{'form':form,'heading':{'seek_service':'Редактировать заказ','offer_service':'Редактировать услугу','seek_learning':'Редактировать запрос на обучение','teach':'Редактировать предложение обучения'}.get(freelance_intent or learning_intent,'Редактировать поиск работы' if job_search else 'Редактировать объявление'),'market_kind':initial['kind'],'listing_editor':True,'editing_listing':True,'job_search':job_search,'freelance_intent':freelance_intent,'learning_intent':learning_intent,'allow_missing_city':initial['status']=='draft'},status=status)
