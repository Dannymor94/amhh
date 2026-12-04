from datetime import date
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from .views import actor_id,denied
from .services import Rejected
from .models import Agreement
from .milestones import propose,transition

def integer(raw):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 1<=int(raw)<=9223372036854775807: raise ValueError('invalid integer')
    return int(raw)

@never_cache
@csrf_protect
@require_POST
def create(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        raw=request.POST.get('due_date','')
        due=date.fromisoformat(raw) if raw else None
        propose(actor,pk,integer(request.POST.get('agreement_revision')),request.POST.get('title'),request.POST.get('responsible'),due)
    except (ValueError,Rejected,Agreement.DoesNotExist): return denied()
    return redirect('thread',pk=pk)

@never_cache
@csrf_protect
@require_POST
def action(request,pk,item_id):
    actor=actor_id(request)
    if actor is None: return denied()
    try: transition(actor,pk,item_id,integer(request.POST.get('revision')),request.POST.get('action'))
    except (ValueError,Rejected,Agreement.DoesNotExist): return denied()
    return redirect('thread',pk=pk)
