"""Offline single-use account recovery, no external identity claims or provider."""
import hashlib
import hmac
import secrets
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import SetPasswordForm, UsernameField
from django.contrib.auth.hashers import check_password
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods
from .auth_throttle import guarded_attempt
from .models import Member,RecoveryCode
from .services import lock_members,Rejected
from .views import actor_id,denied

def code_digest(member_id,encoded_password,code):
    # Password-hash binding invalidates codes even if the password changes
    # outside the intended password-change view.
    payload=f'amhh-recovery-v1:{member_id}:{encoded_password}:{code}'.encode()
    return hmac.new(settings.SECRET_KEY.encode(),payload,hashlib.sha256).hexdigest()

class IssueForm(forms.Form):
    current_password=forms.CharField(label='Текущий пароль',strip=False,widget=forms.PasswordInput(attrs={'autocomplete':'current-password'}))

class RecoveryForm(forms.Form):
    username=UsernameField(max_length=150,label='Имя пользователя')
    code=forms.CharField(min_length=43,max_length=43,label='Резервный код',widget=forms.PasswordInput(attrs={'autocomplete':'off'}))
    new_password1=forms.CharField(label='Новый пароль',strip=False,widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}))
    new_password2=forms.CharField(label='Повторите пароль',strip=False,widget=forms.PasswordInput(attrs={'autocomplete':'new-password'}))

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def issue_code(request):
    actor=actor_id(request)
    if actor is None: return denied()
    form=IssueForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        def issue():
            try: member=lock_members(actor)[actor]
            except Rejected: return denied()
            if member.user_id!=request.user.pk: return denied()
            user=get_user_model().objects.select_for_update().get(pk=member.user_id)
            if not user.is_active or not check_password(form.cleaned_data['current_password'],user.password):
                form.add_error(None,'Не удалось подтвердить текущий пароль.')
                return render(request,'spike/recovery_issue.html',{'form':form})
            code=secrets.token_urlsafe(32)
            RecoveryCode.objects.update_or_create(member=member,defaults={'digest':code_digest(member.pk,user.password,code)})
            response=render(request,'spike/recovery_issue.html',{'recovery_code':code})
            response.amhh_auth_success=True
            return response
        return guarded_attempt(request.user.get_username(),issue)
    return render(request,'spike/recovery_issue.html',{'form':form})

@sensitive_post_parameters()
@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def recover(request):
    if request.user.is_authenticated: return redirect('membership_status')
    form=RecoveryForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        def attempt():
            data=form.cleaned_data
            candidate=Member.objects.filter(user__username=data['username'],active=True,user__is_active=True).values_list('pk',flat=True).first()
            member=None
            if candidate is not None:
                try: member=lock_members(candidate)[candidate]
                except Rejected: pass
            user=get_user_model().objects.select_for_update().filter(pk=member.user_id,is_active=True,username=data['username']).first() if member else None
            record=RecoveryCode.objects.select_for_update().filter(member=member).first() if user else None
            expected=record.digest if record else '0'*64
            supplied=code_digest(member.pk if member else 0,user.password if user else '',data['code'])
            if not hmac.compare_digest(supplied,expected) or record is None:
                form.add_error(None,'Не удалось восстановить доступ. Проверьте имя и резервный код.')
            else:
                password_form=SetPasswordForm(user,{'new_password1':data['new_password1'],'new_password2':data['new_password2']})
                if password_form.is_valid():
                    password_form.save()
                    record.delete()
                    # No login or session hash preservation. All old sessions fail
                    # Django's auth hash check on their next request.
                    return redirect('login')
                for field,errors in password_form.errors.as_data().items():
                    form.add_error(field if field in form.fields else None,errors)
            return render(request,'spike/recovery.html',{'form':form})
        return guarded_attempt(form.cleaned_data['username'],attempt)
    return render(request,'spike/recovery.html',{'form':form})
