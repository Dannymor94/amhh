from uuid import uuid4
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .conversation_views import MessageForm,conflict_draft
from .conversations import MessageNonceConflict
from . import negotiation

def display(request,pk,actor,form=None,status=200):
    try: data=negotiation.page(actor,pk,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/application_chat.html',{**data,'form':form if form is not None else MessageForm(initial={'nonce':uuid4()})},status=status)

@never_cache
@require_GET
def page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    return display(request,pk,actor)

@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_POST
def send(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    form=MessageForm(request.POST)
    if not form.is_valid(): return display(request,pk,actor,form,status=400)
    try: negotiation.send(actor,pk,**form.cleaned_data)
    except MessageNonceConflict:
        return display(request,pk,actor,conflict_draft(form),status=409)
    except Rejected:
        form.add_error(None,'Не удалось отправить сообщение: обсуждение закрыто, превышен лимит или запрос устарел.')
        return display(request,pk,actor,form,status=409)
    response=redirect('application_chat',pk=pk)
    response['Location']+='#chat-end'
    return response
