from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .views import actor_id,denied
from .services import Rejected
from .guide import guide

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=guide(actor)
    except Rejected: return denied()
    return render(request,'spike/guide.html',{'guide':data})

@never_cache
@require_GET
def publication_choices(request):
    if actor_id(request) is None: return denied()
    from .guide import GOALS
    return render(request,'spike/publication_choices.html',{'goals':GOALS})
