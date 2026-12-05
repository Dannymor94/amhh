from django.shortcuts import render,redirect
from django.contrib.auth import update_session_auth_hash
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from .views import actor_id,denied
from .services import Rejected
from .auth_throttle import guarded_attempt
from .handover import propose,decide,page

def number(raw):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 1<=int(raw)<=9223372036854775807: raise Rejected('invalid number')
    return int(raw)

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def handover(request):
    actor=actor_id(request)
    if actor is None: return denied()
    if request.method=='GET':
        try: data=page(actor,request.GET.get('page',1))
        except Rejected: return denied()
        return render(request,'spike/handover.html',data)
    def attempt():
        try:
            action=request.POST.get('action')
            if action=='propose': propose(actor,number(request.POST.get('target')),request.POST.get('password'))
            else:
                decide(actor,number(request.POST.get('handover')),action,request.POST.get('password'))
                if action=='accept':
                    request.user.refresh_from_db(fields=['password'])
                    update_session_auth_hash(request,request.user)
        except Rejected: return denied()
        return redirect('admin_handover')
    return guarded_attempt(request.user.get_username(),attempt)
