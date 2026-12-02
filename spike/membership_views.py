from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .membership import issue,register,decide,pending

class SignupForm(UserCreationForm):
    token=forms.CharField(max_length=100,label='Код приглашения',widget=forms.PasswordInput)
    class Meta:
        model=get_user_model()
        fields=('username',)

class InviteForm(forms.Form):
    unit=forms.IntegerField(min_value=1,max_value=2147483647,label='Номер юнита')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def signup(request):
    form=SignupForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try:
            register(form.cleaned_data['token'],form.cleaned_data['username'],form.cleaned_data['password1'])
            return render(request,'spike/pending.html')
        except (Rejected,ValidationError):
            form.add_error(None,'Регистрация недоступна. Проверьте приглашение.')
    return render(request,'spike/editor.html',{'form':form,'heading':'Регистрация по приглашению'})

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def invite_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    form=InviteForm(request.POST if request.method=='POST' else None)
    try:
        rows=pending(actor)
        token=issue(actor,form.cleaned_data['unit']) if request.method=='POST' and form.is_valid() else None
    except Rejected: return denied()
    return render(request,'spike/invite.html',{'form':form,'rows':rows,'token':token})

@never_cache
@csrf_protect
@require_POST
def decision(request,pk):
    actor=actor_id(request)
    if actor is None or request.POST.get('decision') not in {'approve','reject'}: return denied()
    try: decide(actor,pk,request.POST['decision']=='approve')
    except Rejected: return denied()
    return redirect('invite')
