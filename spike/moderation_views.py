from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST,require_http_methods
from .views import actor_id,denied
from .services import Rejected
from .moderation import report,inspect,decide

@never_cache
@csrf_protect
@require_POST
def submit(request,kind,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: report(actor,kind,pk,request.POST.get('body'))
    except Rejected: return denied()
    return redirect('support')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def review(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        if request.method=='POST':
            revision=int(request.POST.get('revision',''))
            decide(actor,pk,request.POST.get('decision'),revision,request.POST.get('reason'))
            return redirect('content_review',pk=pk)
        data=inspect(actor,pk)
    except (Rejected,ValueError): return denied()
    return render(request,'spike/content_review.html',data)
