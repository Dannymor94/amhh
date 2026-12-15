from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.utils.decorators import method_decorator
from .auth_throttle import guarded_attempt
from django.urls import reverse
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .membership import issue,register,decide,pending,InvitationLimit

class SignupForm(UserCreationForm):
    def __init__(self,*args,**kwargs):
        from .admission_policy import current
        self.policy=current()
        super().__init__(*args,**kwargs)
        if self.policy:
            self.fields['policy_digest']=forms.CharField(widget=forms.HiddenInput,initial=self.policy['digest'])
            self.fields['rules']=forms.BooleanField(label='Принимаю правила сообщества')
            self.fields['notice']=forms.BooleanField(label='Ознакомился с уведомлением об обработке данных')
            self.fields['adult']=forms.BooleanField(label='Мне исполнилось 18 лет')
    token=forms.CharField(max_length=100,label='Код приглашения',widget=forms.PasswordInput(attrs={'autocomplete':'off'},render_value=True),help_text='Из ссылки код подставляется автоматически. Если его нет, вставьте код из приглашения.')
    class Meta:
        model=get_user_model()
        fields=('username',)

class InviteForm(forms.Form):
    unit=forms.IntegerField(min_value=1,max_value=2147483647,label='Номер юнита')

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def signup(request):
    form=SignupForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            register(form.cleaned_data['token'],form.cleaned_data['username'],form.cleaned_data['password1'],
                     policy_digest=form.cleaned_data.get('policy_digest'),rules=form.cleaned_data.get('rules',False),
                     notice=form.cleaned_data.get('notice',False),adult=form.cleaned_data.get('adult',False))
            response=render(request,'spike/pending.html')
            response['Referrer-Policy']='same-origin'
            return response
        except (Rejected,ValidationError):
            form.add_error(None,'Регистрация недоступна. Проверьте приглашение.')
    response=render(request,'spike/signup.html',{'form':form,'admission_policy':form.policy})
    response['Referrer-Policy']='same-origin'
    return response

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def invite_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    member=request.user.member
    own_unit=member.unit if member.role=='unit_representative' else None
    data=request.POST if request.method=='POST' else None
    if data is not None and own_unit is not None and 'unit' not in data:
        data=data.copy()
        data['unit']=own_unit
    form=InviteForm(data,initial={'unit':own_unit} if own_unit is not None else None)
    if own_unit is not None:
        form.fields['unit'].widget=forms.HiddenInput()
    try:
        rows=pending(actor)
        token=issue(actor,form.cleaned_data['unit']) if request.method=='POST' and form.is_valid() else None
    except InvitationLimit:
        form.add_error(None,'Достигнут лимит приглашений. Дождитесь использования или истечения действующих кодов либо окончания суточного периода.')
        response=render(request,'spike/invite.html',{'form':form,'rows':rows,'token':None,'own_unit':own_unit},status=429)
        response['Cache-Control']='no-store'
        response['Referrer-Policy']='same-origin'
        return response
    except Rejected: return denied()
    invitation_url=request.build_absolute_uri(reverse('signup'))+'#invite='+token if token else None
    response=render(request,'spike/invite.html',{'form':form,'rows':rows,'token':token,'invitation_url':invitation_url,'own_unit':own_unit})
    response['Referrer-Policy']='same-origin'
    return response

@never_cache
@csrf_protect
@require_POST
def decision(request,pk):
    actor=actor_id(request)
    if actor is None or request.POST.get('decision') not in {'approve','reject'}: return denied()
    try: decide(actor,pk,request.POST['decision']=='approve')
    except Rejected: return denied()
    return redirect('invite')

class MemberLoginView(LoginView):
    template_name='spike/login.html'
    def post(self,request,*args,**kwargs):
        return guarded_attempt(request.POST.get('username',''),lambda: super(MemberLoginView,self).post(request,*args,**kwargs))
    def get_form(self,form_class=None):
        from django.conf import settings
        form=super().get_form(form_class)
        roles=['demo_specialist','demo_employer','demo_teacher','demo_rep','demo_admin','demo_pending']
        if getattr(settings,'DEMO_ROLE_CHOOSER',False):
            selected=self.request.GET.get('role','')
            if selected in roles and not form.is_bound: form.initial['username']=selected
        return form
    def get_context_data(self,**kwargs):
        from django.conf import settings
        context=super().get_context_data(**kwargs)
        context['demo_roles']=getattr(settings,'DEMO_ROLE_CHOOSER',False)
        return context
    def get_success_url(self):
        if actor_id(self.request) is None:
            return reverse('membership_status')
        return super().get_success_url()

@never_cache
@require_http_methods(['GET'])
def membership_status(request):
    if not request.user.is_authenticated: return redirect('login')
    if actor_id(request) is not None: return redirect('opportunities')
    # Only the signed-in member's own admission state. No reviewer identity,
    # reasons or other participants are disclosed by this screen.
    from .models import Member,Invitation,MembershipDecision
    member=Member.objects.filter(user_id=request.user.pk).first()
    status='unavailable'
    if member is not None:
        decision=MembershipDecision.objects.filter(member=member).values_list('approved',flat=True).first()
        if decision is False:
            status='rejected'
        elif decision is True:
            status='unavailable'
        elif not member.active and member.minimized_at is None and Invitation.objects.filter(used_by=member).exists():
            status='pending'
    return render(request,'spike/pending.html',{'signed_in':True,'membership_state':status})


@method_decorator(never_cache,name='dispatch')
class MemberPasswordChangeView(PasswordChangeView):
    def post(self,request,*args,**kwargs):
        def change():
            from .credential_guard import locked_account
            # Same member/user lock order as recovery and succession. Verify
            # the session again after locking, not just at middleware entry.
            try: _,user=locked_account(request)
            except Rejected: return denied()
            request.user=user
            response=super(MemberPasswordChangeView,self).post(request,*args,**kwargs)
            if response.status_code==302:
                from .models import RecoveryCode
                RecoveryCode.objects.filter(member__user_id=request.user.pk).delete()
            return response
        return guarded_attempt(request.user.get_username(),change)


@never_cache
@require_http_methods(['GET'])
def managed(request):
    from .membership import managed_members
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=managed_members(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/managed_members.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def revoke(request,pk):
    from .services import revoke_member
    actor=actor_id(request)
    if actor is None or request.POST.get('confirm')!='revoke': return denied()
    try: revoke_member(actor,pk)
    except Rejected: return denied()
    return redirect('managed_members')
