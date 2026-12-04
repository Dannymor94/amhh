from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .views import actor_id,denied
from .appeals import escalation_queue
from .services import Rejected

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=escalation_queue(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/escalations.html',{'rows':rows,'pager':pager})
