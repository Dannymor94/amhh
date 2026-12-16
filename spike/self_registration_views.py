"""Public self-signup and scoped post-registration review."""
from django import forms
from django.contrib.auth import get_user_model,login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.password_validation import password_validators_help_text_html
from django.utils.html import format_html
from django.core.exceptions import ValidationError
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .admission_policy import current
from .request_budget import anonymous_client_limit,refuse
from . import self_registration as service
from .services import Rejected
from .views import actor_id,denied

class RegistrationForm(UserCreationForm):
    first_name=forms.CharField(max_length=120,label='Имя',widget=forms.TextInput(attrs={'autocomplete':'name'}))
    class Meta:
        model=get_user_model()
        fields=('first_name','username')
    def __init__(self,*args,**kwargs):
        self.policy=current()
        super().__init__(*args,**kwargs)
        self.fields['username'].label='Логин'
        self.fields['username'].help_text=''
        self.fields['password1'].max_length=1024
        self.fields['password2'].max_length=1024
        from django.core.validators import MaxLengthValidator
        for key in ('password1','password2'):
            self.fields[key].validators.append(MaxLengthValidator(1024))
            self.fields[key].widget.attrs['maxlength']=1024
        self.fields['password1'].label='Пароль'
        self.fields['password1'].help_text=format_html('{}<p>Не более 1024 символов.</p>', password_validators_help_text_html())
        self.fields['password1'].widget.attrs['aria-describedby']='id_password1_helptext'
        self.fields['password2'].label='Повторите пароль'
        self.fields['password2'].help_text=''
        if self.policy:
            self.fields['policy_digest']=forms.CharField(widget=forms.HiddenInput,initial=self.policy['digest'])
            self.fields['rules']=forms.BooleanField(label='Принимаю правила сообщества')
            self.fields['notice']=forms.BooleanField(label='Ознакомился с уведомлением об обработке данных')
            self.fields['adult']=forms.BooleanField(label='Мне исполнилось 18 лет')

def signup_budget(request):
    if getattr(request,'amhh_anonymous_budget_checked',False): return None
    try:
        delay=anonymous_client_limit(request)
    except ValueError:
        return refuse(503,'Регистрация временно недоступна.',5)
    return refuse(429,'Слишком много попыток. Повторите позже.',delay) if delay is not None else None

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def signup(request):
    if request.user.is_authenticated:
        return redirect('personal_feed' if actor_id(request) is not None else 'membership_status')
    if request.method=='POST':
        limited=signup_budget(request)
        if limited is not None: return limited
    form=RegistrationForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        d=form.cleaned_data
        try:
            member=service.register(d['first_name'],d['username'],d['password1'],d['password2'],
                policy_digest=d.get('policy_digest'),rules=d.get('rules',False),
                notice=d.get('notice',False),adult=d.get('adult',False))
        except service.RegistrationBusy:
            return refuse(503,'Регистрация временно недоступна. Повторите позже.',60)
        except (Rejected,ValidationError):
            form.add_error(None,'Не удалось создать аккаунт. Проверьте данные.')
        else:
            login(request,member.user,backend='django.contrib.auth.backends.ModelBackend')
            return redirect('personal_feed')
    return render(request,'spike/self_signup.html',{'form':form,'admission_policy':form.policy})

@never_cache
@require_GET
def review(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: item=service.details(actor,pk)
    except Rejected: return denied()
    return render(request,'spike/registration_review.html',{'item':item})

@never_cache
@csrf_protect
@require_POST
def checked(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: service.mark_reviewed(actor,pk)
    except Rejected: return denied()
    return redirect('registration_review',pk=pk)

@never_cache
@require_GET
def queue(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=service.review_queue(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/registration_queue.html',{'rows':rows,'pager':pager})

@never_cache
@require_GET
def public_rules(request):
    from django.conf import settings
    from django.http import Http404
    if not getattr(settings,'REAL_MVP',False): raise Http404
    return render(request,'spike/public_rules.html',{'admission_policy':current()})
