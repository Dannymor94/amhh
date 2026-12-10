from django.http import HttpResponse
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET,require_http_methods
from .views import actor_id,denied
from .services import Rejected
from . import avatars

@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(['GET','POST'])
def edit(request,kind):
    actor=actor_id(request)
    if actor is None: return denied()
    try: row=avatars.initial(actor,kind)
    except Rejected: return denied()
    error=''
    if request.method=='POST':
        if request.content_type!='application/x-www-form-urlencoded': return HttpResponse(status=415)
        if len(request.body)>65536: return HttpResponse(status=413)
        try:
            avatars.change(actor,kind,request.POST.get('version'),request.POST.get('action'),request.POST.get('pixels',''))
            return redirect('avatar_edit',kind=kind)
        except Rejected: error='Фотография не сохранена: проверьте изображение или обновите страницу.'
        try: row=avatars.initial(actor,kind)
        except Rejected: return denied()
    return render(request,'spike/avatar_editor.html',{'kind':kind,'row':row,'error':error},status=400 if error else 200)

def response(actor,kind,pk=None):
    try: data=avatars.read(actor,kind,pk)
    except Rejected: return denied()
    out=HttpResponse(data,content_type='image/png')
    out['Content-Disposition']='inline; filename="avatar.png"'
    out['X-Content-Type-Options']='nosniff'
    out['Cross-Origin-Resource-Policy']='same-origin'
    out['Content-Security-Policy']="default-src 'none'; sandbox"
    return out

@never_cache
@require_GET
def own_image(request,kind):
    actor=actor_id(request)
    return denied() if actor is None else response(actor,kind)

@never_cache
@require_GET
def image(request,pk,kind):
    actor=actor_id(request)
    return denied() if actor is None else response(actor,kind,pk)
