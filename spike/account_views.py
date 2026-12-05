from django.shortcuts import render, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods, require_GET, require_POST
from .views import actor_id, denied
from .account import ProfileForm, ListingForm, profile_initial, save_profile, publish, workspace, StaleProfile
from .services import accept, decide_application, Rejected
from .models import Application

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
            return redirect('workspace')
    except Rejected: return denied()
    return render(request,'spike/editor.html',{'form':form,'heading':'Мой профиль'})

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
    form=ListingForm(request.POST if request.method=='POST' else None,initial=initial)
    if request.method=='POST' and form.is_valid():
        action=request.POST.get('action','publish')
        if action not in {'publish','draft'}: return denied()
        try: listing=publish(actor,form.cleaned_data,draft=action=='draft')
        except Rejected:
            form.add_error(None,'Не удалось опубликовать объявление: проверьте параметры, лимит или откройте новую форму.')
        else: return redirect('listing_detail',pk=listing.pk)
    return render(request,'spike/editor.html',{'form':form,'heading':'Новое объявление','market_kind':form['kind'].value(),'listing_editor':True})

@never_cache
@require_GET
def workspace_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    pages={name:request.GET.get(name,1) for name in ('publications','incoming','outgoing','agreements','finished')}
    focus=None
    lane=request.GET.get('focus_lane',''); raw=request.GET.get('focus_id','')
    if lane or raw:
        if lane not in {'incoming','outgoing','publications'} or not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 1<=int(raw)<=9223372036854775807:
            return denied()
        focus=(lane,int(raw))
    try: data=workspace(actor,request.GET.get('domain','all'),pages,focus)
    except Rejected: return denied()
    return render(request,'spike/workspace.html',data)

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
    if request.POST.get('open_thread')=='1': return redirect('thread',pk=agreement.pk)
    return redirect('workspace')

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
        transition(actor,pk,revision,request.POST.get('action'))
    except (ValueError,Rejected): return denied()
    return redirect('workspace')

@never_cache
@csrf_protect
@require_POST
def application_decision(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: decide_application(pk,actor,request.POST.get('action'))
    except (Rejected,Application.DoesNotExist): return denied()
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
    status=200
    if request.method=='POST' and form.is_valid():
        try: update_listing(actor,pk,form.cleaned_data)
        except Rejected:
            form.add_error(None,'Не удалось сохранить: объявление изменилось, связано с инициативой или принятой договорённостью. Проверьте актуальные данные.')
            status=409
        else: return redirect('listing_detail',pk=pk)
    return render(request,'spike/editor.html',{'form':form,'heading':'Редактировать объявление','market_kind':initial['kind']},status=status)
