from django import forms
from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .market_auto import personal_feed,subscribe,unsubscribe,set_repeat
from .market_contract import LABELS,INTENTS,FORMATS
from .models import Listing

class WatchForm(forms.Form):
    intent=forms.ChoiceField(choices=list(LABELS.items()),label='Тип интересующей публикации')
    skill=forms.CharField(max_length=120,label='Навык или тема')
    fmt=forms.ChoiceField(choices=[('unspecified','Любой'),('remote','Удалённо'),('onsite','Очно'),('hybrid','Гибрид'),('course','Курс'),('mentoring','Наставничество')],label='Формат')
    def clean(self):
        data=super().clean()
        intent=data.get('intent')
        if intent and data.get('fmt') not in FORMATS[INTENTS[intent][0]]:
            self.add_error('fmt','Формат не соответствует направлению.')
        return data

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def feed(request):
    actor=actor_id(request)
    if actor is None: return denied()
    form=WatchForm(request.POST if request.method=='POST' else None)
    if request.method=='POST' and form.is_valid():
        try: subscribe(actor,**form.cleaned_data)
        except Rejected: form.add_error(None,'Не удалось создать подписку. Проверьте лимит и параметры.')
        else: return redirect(reverse('personal_feed')+'#subscriptions')
    try:
        data=personal_feed(actor)
        from .guide import guide
        data['guide']=guide(actor)
    except Rejected: return denied()
    return render(request,'spike/personal_feed.html',{'form':form,**data})

@never_cache
@csrf_protect
@require_POST
def delete_watch(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: unsubscribe(actor,pk)
    except Rejected: return denied()
    return redirect(reverse('personal_feed')+'#subscriptions')

@never_cache
@csrf_protect
@require_POST
def repeat(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: set_repeat(actor,pk,int(request.POST.get('revision','')),int(request.POST.get('days','')))
    except (ValueError,Rejected,Listing.DoesNotExist): return denied()
    return redirect('workspace')
