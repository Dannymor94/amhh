from django import forms
from django.contrib.auth.hashers import check_password
from django.http import JsonResponse
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from . import privacy as p
from .auth_throttle import guarded_attempt
from .services import Rejected
from .views import actor_id,denied

SECTION_LABELS={'admission':'Подтверждения при регистрации','avatars':'Мои фотографии (PNG, base64)','resume_draft':'Черновик резюме','application_messages':'Мои сообщения по откликам','candidate_invites_sent':'Мои приглашения кандидатам','candidate_invites_received':'Полученные приглашения на вакансии','content_appeals':'Мои апелляции модерации','ticket_handoffs':'Переданные мной обращения','milestones':'Предложенные мной этапы','cancellations':'Мои предложения об отмене','favorites':'Избранные объявления','saved_searches':'Сохранённые поиски','handover_sent':'Предложенные передачи полномочий','handover_received':'Полученные предложения полномочий','contact_blocks':'Мои блокировки знакомств','contact_requests':'Отправленные знакомства','contact_replies':'Мои ответы на знакомства','profile':'Профиль','listings':'Объявления','applications':'Отклики','messages':'Отправленные сообщения','reviews':'Отзывы','confirmations':'Подтверждения','terms':'Предложения условий','approvals':'Согласования','initiatives':'Инициативы','votes':'Голоса','groups':'Мои учебные группы','interests':'Участие в группах','gratitude':'Благодарности','support':'Мои обращения','notifications':'Уведомления','subscriptions':'Подписки','recurrences':'Повторные потребности','requests':'Запросы на удаление','review_grants':'Полномочия на приёмку','initiative_reviews':'Мои решения о приёмке','appeals':'Мои апелляции'}

class ExportForm(forms.Form):
    def __init__(self,*args,**kwargs):
        kwargs.setdefault('auto_id','id_export_%s')
        super().__init__(*args,**kwargs)
    section=forms.ChoiceField(choices=[('account','Аккаунт'),*((key,SECTION_LABELS[key]) for key in p.SECTIONS)],label='Раздел')
    after=forms.IntegerField(min_value=0,max_value=9223372036854775807,initial=0,label='Курсор продолжения (0 для начала)')
    password=forms.CharField(strip=False,widget=forms.PasswordInput,label='Текущий пароль')

class RequestForm(forms.Form):
    action=forms.ChoiceField(choices=[('request','Подать запрос'),('cancel','Отменить запрос')],label='Действие')
    request_id=forms.IntegerField(required=False,min_value=1,max_value=9223372036854775807,label='Номер запроса (только для отмены)')
    password=forms.CharField(strip=False,widget=forms.PasswordInput,label='Текущий пароль')

def user_id(request):
    return request.user.pk if request.user.is_authenticated and request.user.is_active else None

def verified(request,password):
    from .credential_guard import locked_account
    # Keep both locks through export/request mutation in the outer throttle
    # transaction. Revoked/pending members retain own-data access.
    try: _,user=locked_account(request)
    except Rejected: return False
    return check_password(password,user.password)

def display(request,uid,export_form=None,request_form=None):
    try: rows,pager=p.own_requests(uid,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/privacy.html',{'rows':rows,'pager':pager,'export_form':export_form or ExportForm(),'request_form':request_form or RequestForm()})

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def page(request):
    uid=user_id(request)
    if uid is None: return denied()
    if request.method=='GET': return display(request,uid)
    action=request.POST.get('operation')
    form=ExportForm(request.POST) if action=='export' else RequestForm(request.POST) if action=='request' else None
    if form is None: return denied()
    def show(): return display(request,uid,export_form=form if action=='export' else None,request_form=form if action=='request' else None)
    if not form.is_valid(): return show()
    def attempt():
        if not verified(request,form.cleaned_data['password']):
            form.add_error('password','Не удалось подтвердить пароль.')
            return show()
        try:
            if action=='export':
                data=p.export_section(uid,form.cleaned_data['section'],form.cleaned_data['after'])
                response=JsonResponse(data,json_dumps_params={'ensure_ascii':False})
                response['Content-Disposition']='attachment; filename="amhh-personal-data.json"'
                response.amhh_auth_success=True
                return response
            p.change_request(uid,form.cleaned_data['action'],form.cleaned_data['request_id'])
            return redirect('privacy')
        except Rejected: return denied()
    return guarded_attempt(request.user.get_username(),attempt)

@never_cache
@require_GET
def queue(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=p.admin_requests(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/privacy_queue.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def acknowledge(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: p.acknowledge(actor,pk)
    except Rejected: return denied()
    return redirect('privacy_queue')
