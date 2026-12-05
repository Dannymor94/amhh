from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from .views import actor_id,denied
from .services import Rejected
from .ticket_handoff import transfer,options,RetryTransfer

def number(raw,minimum=1):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not minimum<=int(raw)<=9223372036854775807: raise ValueError('invalid number')
    return int(raw)

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        if request.method=='POST':
            transfer(actor,pk,number(request.POST.get('target')),number(request.POST.get('revision'),0),request.POST.get('reason'))
            return redirect('support')
        data=options(actor,pk)
    except RetryTransfer:
        try: data=options(actor,pk)
        except Rejected: return denied()
        return render(request,'spike/ticket_handoff.html',{**data,'retry_required':True},status=409)
    except (ValueError,Rejected): return denied()
    return render(request,'spike/ticket_handoff.html',data)
