from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .notifications import inbox_page,mark_read

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=inbox_page(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/inbox.html',data)

@never_cache
@csrf_protect
@require_POST
def read(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: mark_read(actor,pk)
    except Rejected: return denied()
    try: number=int(request.POST.get('page',1))
    except (ValueError,TypeError): number=1
    return redirect(reverse('inbox',query={'page':number}) if 1<number<=2147483647 else reverse('inbox'))

@never_cache
@csrf_protect
@require_POST
def read_all(request):
    actor=actor_id(request)
    if actor is None: return denied()
    from .notifications import mark_all_read
    try: mark_all_read(actor)
    except Rejected: return denied()
    return redirect('inbox')
