from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .views import actor_id, denied
from .opportunity_map import skill_map
from .services import Rejected

@never_cache
@require_GET
def map_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows=skill_map(actor)
    except Rejected: return denied()
    return render(request,'spike/skill_map.html',{'rows':rows})
