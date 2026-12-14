import uuid
from django import forms
from django.shortcuts import render, redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST
from .views import actor_id, denied
from .conversations import thread,send,review,MessageNonceConflict
from .services import Rejected,confirm,propose_terms,approve_terms,decline_terms
from .models import Agreement

class MessageForm(forms.Form):
    nonce=forms.UUIDField(widget=forms.HiddenInput)
    body=forms.CharField(max_length=2000,widget=forms.Textarea(attrs={'rows':3}),label='Сообщение')

def conflict_draft(form):
    # The server has confirmed the prior nonce committed with different text.
    # The changed draft was not sent. Only an explicit subsequent POST can send it.
    draft=MessageForm({'nonce':uuid.uuid4(),'body':form.cleaned_data['body']})
    draft.is_valid()
    draft.add_error(None,'Предыдущая отправка уже сохранена. Изменённый текст не отправлен. Проверьте переписку и нажмите «Отправить», только если хотите отправить его новым сообщением.')
    return draft

class ReviewForm(forms.Form):
    def __init__(self,*args,**kwargs):
        kwargs.setdefault('auto_id','id_review_%s')
        super().__init__(*args,**kwargs)

    score=forms.TypedChoiceField(choices=[(n,str(n)) for n in range(1,6)],coerce=int,label='Оценка')
    body=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Отзыв')
    aggregate_consent=forms.BooleanField(required=False,label='Разрешаю учитывать оценку в сводном рейтинге собеседника (без текста отзыва)')

def page(request,pk,actor,message_form=None,review_form=None,status=200):
    try: data=thread(pk,actor,request.GET.get('page',1) if request.method=='GET' else 1)
    except Rejected: return denied()
    return render(request,'spike/thread.html',{**data,
        'message_form':message_form if message_form is not None else MessageForm(initial={'nonce':uuid.uuid4()}),
        'review_form':review_form if review_form is not None else ReviewForm()},status=status)

@never_cache
@require_GET
def thread_page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    return page(request,pk,actor)

@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_POST
def message_send(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    form=MessageForm(request.POST)
    if not form.is_valid(): return page(request,pk,actor,message_form=form,status=400)
    try: send(pk,actor,**form.cleaned_data)
    except MessageNonceConflict:
        return page(request,pk,actor,message_form=conflict_draft(form),status=409)
    except Rejected:
        form.add_error(None,'Не удалось отправить сообщение. Проверьте состояние договорённости.')
        # page() independently authorizes read access before echoing a bound form.
        return page(request,pk,actor,message_form=form,status=409)
    response=redirect('thread',pk=pk)
    response['Location']+='#chat-end'
    return response

@never_cache
@csrf_protect
@require_POST
def review_send(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    form=ReviewForm(request.POST)
    if not form.is_valid(): return page(request,pk,actor,review_form=form)
    try: review(pk,actor,**form.cleaned_data)
    except Rejected: return denied()
    return redirect('thread',pk=pk)

@never_cache
@csrf_protect
@require_POST
def review_visibility(request,pk):
    actor=actor_id(request)
    action=request.POST.get('consent')
    if actor is None or action not in {'allow','withdraw'}: return denied()
    from .conversations import review_visibility as change
    try: change(pk,actor,action=='allow')
    except Rejected: return denied()
    return redirect('thread',pk=pk)

@never_cache
@csrf_protect
@require_POST
def agreement_action(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        rev=int(request.POST.get('revision',''))
        if rev<1: raise ValueError()
        action=request.POST.get('action')
        if action=='confirm': confirm(pk,actor,rev,request.POST.get('evidence'))
        elif action=='propose': propose_terms(pk,actor,rev,request.POST.get('terms'))
        elif action=='approve': approve_terms(pk,actor,rev)
        elif action=='decline': decline_terms(pk,actor,rev)
        elif action=='cancel_propose':
            from .cancellation import propose
            propose(actor,pk,rev,request.POST.get('reason'))
        elif action in {'cancel_accept','cancel_decline','cancel_withdraw'}:
            from .cancellation import decide
            decide(actor,pk,rev,action.removeprefix('cancel_'))
        elif action=='dispute':
            from .disputes import open_dispute
            open_dispute(actor,pk,rev,request.POST.get('reason'))
        else: raise Rejected('invalid action')
    except (ValueError,Rejected,Agreement.DoesNotExist): return denied()
    return redirect('thread',pk=pk)
