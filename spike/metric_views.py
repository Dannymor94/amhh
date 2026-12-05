from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .views import actor_id,denied
from .services import Rejected
from .metrics import dashboard

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: weeks=dashboard(actor)
    except Rejected: return denied()
    return render(request,'spike/metrics.html',{'weeks':weeks})
