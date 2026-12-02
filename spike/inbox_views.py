from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .notifications import inbox,mark_read

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows=inbox(actor)
    except Rejected: return denied()
    return render(request,'spike/inbox.html',{'rows':rows})

@never_cache
@csrf_protect
@require_POST
def read(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: mark_read(actor,pk)
    except Rejected: return denied()
    return redirect('inbox')
