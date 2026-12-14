import uuid
from django import forms
from django.conf import settings
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .views import actor_id,denied
from .services import Rejected
from . import community as c

class ProposalForm(forms.Form):
    title=forms.CharField(max_length=120,label='Название')
    description=forms.CharField(max_length=2000,label='Описание',widget=forms.Textarea(attrs={'rows':4}))

class ReportForm(forms.Form):
    nonce=forms.UUIDField(widget=forms.HiddenInput,required=False)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['nonce'].required=getattr(settings,'REQUIRE_FEEDBACK_NONCE',False)
    category=forms.ChoiceField(choices=[('support','Помощь'),('technical','Техническая ошибка'),('complaint','Жалоба'),('suggestion','Предложение')],label='Категория')
    body=forms.CharField(max_length=2000,label='Обращение',widget=forms.Textarea(attrs={'rows':4}))

@never_cache
@require_GET
def center(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=c.community_page(actor)
    except Rejected: return denied()
    return render(request,'spike/community.html',data)

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def new_item(request,kind):
    actor=actor_id(request)
    if actor is None: return denied()
    if kind not in {'initiative','group'}: return denied()
    form=ProposalForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try: (c.propose if kind=='initiative' else c.create_group)(actor,**form.cleaned_data)
        except c.RateLimited: form.add_error(None,'Дневной лимит инициатив исчерпан. Попробуйте позже.')
        except Rejected: return denied()
        else: return redirect('community')
    return render(request,'spike/editor.html',{'form':form,'heading':'Новая инициатива' if kind=='initiative' else 'Новая учебная группа'})

@never_cache
@csrf_protect
@require_POST
def action(request,kind,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    functions={'vote':c.vote,'unvote':c.withdraw_vote,'leave':c.leave_group,'publish':c.publish_task,'interest':c.interest,'start':c.start_group,'thank':c.thank,'close':c.close_ticket}
    if kind in {'appeal','review_appeal'}:
        from .appeals import submit,resolve as resolve_appeal
        try:
            if kind=='appeal': submit(actor,pk,request.POST.get('reason'))
            else: resolve_appeal(actor,pk,request.POST.get('decision'),request.POST.get('reason'))
        except Rejected: return denied()
        return redirect('support')
    if kind=='resolve':
        from .disputes import resolve
        try: resolve(actor,pk,request.POST.get('decision'),request.POST.get('reason'))
        except Rejected: return denied()
        return redirect('support')
    if kind=='reply_close':
        try: c.close_ticket(actor,pk,reply=request.POST.get('reply',''))
        except Rejected: return denied()
        return redirect('support')
    if kind not in functions: return denied()
    try:
        if kind=='publish': c.publish_task(actor,pk,request.POST.get('reason'))
        else: functions[kind](actor,pk)
    except Rejected: return denied()
    if kind=='thank': return redirect('thread',pk=pk)
    return redirect('support' if kind=='close' else 'community')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def support(request):
    actor=actor_id(request)
    if actor is None: return denied()
    form=ReportForm(request.POST if request.method=='POST' else None,initial={'category':'suggestion','nonce':uuid.uuid4()})
    try:
        if request.method=='POST' and form.is_valid():
            try: c.report(actor,**form.cleaned_data)
            except c.FeedbackConflict: form.add_error(None,'Эта отправка уже использована. Проверьте прежнее обращение. Для нового обращения откройте новую форму; текущий текст сохранён ниже.')
            except c.RateLimited: form.add_error(None,'Дневной лимит обращений исчерпан. Новое обращение не создано.')
            else:
                request.session['feedback_receipt_actor']=actor
                return redirect('support')
        target=request.GET.get('ticket') if request.method=='GET' else None
        if target is not None:
            if not target.isascii() or not target.isdecimal() or len(target)>19 or not 1<=int(target)<=9223372036854775807: return denied()
            target=int(target)
        rows,pager=c.tickets_page(actor,request.GET.get('page',1),ticket_id=target)
    except Rejected: return denied()
    sent=request.method=='GET' and request.session.pop('feedback_receipt_actor',None)==actor
    return render(request,'spike/support.html',{'form':form,'rows':rows,'pager':pager,'sent':sent,'target':target,'can_route':request.user.member.role=='central_admin'})
