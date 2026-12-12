from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .ui_receipts import issue,consume
from .saved_market import favorite,save_search,remove_search,page

@never_cache
@require_GET
def saved(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=page(actor,request.GET.get('favorite_page',1),request.GET.get('search_page',1))
    except Rejected: return denied()
    data['operation_receipt']=consume(request,actor,'saved_market')
    return render(request,'spike/saved_market.html',data)

@never_cache
@csrf_protect
@require_POST
def listing(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    action=request.POST.get('action')
    try: favorite(actor,pk,action)
    except Rejected: return denied()
    issue(request,actor,'saved_market','favorite_add' if action=='add' else 'favorite_remove')
    return redirect('saved_market')

@never_cache
@csrf_protect
@require_POST
def save(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: save_search(actor,request.POST.get('q',''),request.POST.get('kind','all'),request.POST.get('side','all'),request.POST.get('format','all'),request.POST)
    except Rejected: return denied()
    issue(request,actor,'saved_market','search_save')
    return redirect('saved_market')

@never_cache
@csrf_protect
@require_POST
def remove(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: remove_search(actor,pk)
    except Rejected: return denied()
    issue(request,actor,'saved_market','search_remove')
    return redirect('saved_market')
