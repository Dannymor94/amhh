from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .views import actor_id,denied
from .services import Rejected
from .content_appeals import owner_page,submit,inspect,resolve
from .ticket_handoff_views import number

@never_cache
@require_GET
def index(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=owner_page(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/content_appeals.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def create(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: submit(actor,pk,request.POST.get('reason'))
    except Rejected: return denied()
    return redirect('content_appeals')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def review(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        if request.method=='POST':
            resolve(actor,pk,request.POST.get('decision'),number(request.POST.get('revision'),0),request.POST.get('reason'))
            return redirect('support')
        data=inspect(actor,pk)
    except (Rejected,ValueError): return denied()
    return render(request,'spike/content_appeal_review.html',data)
