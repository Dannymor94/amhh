from django import forms
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods
from .initiative_review import review_page,grant_review,revoke_review,assess
from .services import Rejected
from .views import actor_id,denied

class GrantForm(forms.Form):
    reviewer=forms.IntegerField(min_value=1,max_value=9223372036854775807,label='Номер участника')
    days=forms.IntegerField(min_value=1,max_value=30,initial=7,label='Срок полномочия (дни)')

class ReviewForm(forms.Form):
    grant_id=forms.IntegerField(min_value=0,max_value=9223372036854775807,widget=forms.HiddenInput)
    decision=forms.ChoiceField(choices=[('accepted','Принять результат'),('changes_requested','Нужны доработки')],label='Решение')
    reason=forms.CharField(max_length=2000,widget=forms.Textarea(attrs={'rows':4}),label='Публичное обоснование без личных данных')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=review_page(actor,pk)
    except Rejected: return denied()
    action=request.POST.get('action') if request.method=='POST' else None
    grant_form=GrantForm(request.POST if action=='grant' else None)
    review_form=ReviewForm(request.POST if action=='review' else None,initial={'grant_id':data['review_grant']})
    if request.method=='POST':
        try:
            if action=='grant' and data['admin']:
                if grant_form.is_valid():
                    grant_review(actor,pk,**grant_form.cleaned_data)
                    return redirect('initiative_review',pk=pk)
            elif action=='revoke' and data['admin']:
                grant_id=int(request.POST.get('grant_id',''))
                if not 1<=grant_id<=9223372036854775807: return denied()
                revoke_review(actor,pk,grant_id)
                return redirect('initiative_review',pk=pk)
            elif action=='review' and data['can_review']:
                if review_form.is_valid():
                    assess(actor,pk,**review_form.cleaned_data)
                    return redirect('initiative_review',pk=pk)
            else: return denied()
        except (Rejected,ValueError): return denied()
    return render(request,'spike/initiative_review.html',{**data,'grant_form':grant_form,'review_form':review_form})
