from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected,retry_failed
from .admin_actions import history,failures

@never_cache
@require_GET
def audit_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=history(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/admin_audit.html',{'rows':rows,'pager':pager})

@never_cache
@require_GET
def failure_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=failures(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/admin_failures.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def retry(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        token=int(request.POST.get('token',''))
        if not 0<=token<=9223372036854775807: return denied()
        retry_failed(pk,actor,token)
    except (ValueError,Rejected): return denied()
    return redirect('admin_failures')
