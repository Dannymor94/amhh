from django import forms
from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .ui_receipts import issue,consume
from .market_auto import personal_feed,subscribe,unsubscribe,set_repeat
from .market_contract import INTENTS,FORMATS
from .models import Listing,MarketSubscription
from .search import search_filters
from .services import lock_members
from django.db import transaction

WATCH_LABELS={'hire':'Новые вакансии','seek_job':'Ищут работу','seek_service':'Новые заказы','offer_service':'Новые услуги','seek_learning':'Запросы на обучение','teach':'Предложения обучения'}
WATCH_FORMATS={'unspecified':'Любой формат','remote':'Удалённо','onsite':'Очно','hybrid':'Гибрид','course':'Курс','mentoring':'Наставничество'}

class WatchForm(forms.Form):
    intent=forms.ChoiceField(choices=[('','Выберите тип объявления'),*WATCH_LABELS.items()],label='О каких объявлениях уведомлять')
    skill=forms.CharField(max_length=120,label='Навык или тема',help_text='Одно точное название навыка или темы, например Python.')
    fmt=forms.ChoiceField(choices=list(WATCH_FORMATS.items()),label='Формат')
    def clean(self):
        data=super().clean()
        intent=data.get('intent')
        if intent and data.get('fmt') not in FORMATS[INTENTS[intent][0]]:
            self.add_error('fmt','Формат не соответствует направлению.')
        return data

class MultiWatchForm(WatchForm):
    intent=forms.MultipleChoiceField(choices=list(WATCH_LABELS.items()),widget=forms.CheckboxSelectMultiple,label='О каких объявлениях уведомлять')

    def clean(self):
        # Skip the single-choice validation in WatchForm.
        data=forms.Form.clean(self)
        intents=data.get('intent',[])
        fmt=data.get('fmt')
        if fmt and any(fmt not in FORMATS[INTENTS[intent][0]] for intent in intents):
            self.add_error('fmt','Формат не соответствует направлению. Для разных направлений выберите любой формат.')
        return data

@transaction.atomic
def subscribe_many(actor,intent,skill,fmt):
    lock_members(actor)
    for value in dict.fromkeys(intent):
        subscribe(actor,value,skill,fmt)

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

def watch_initial(params):
    # Search context is only a suggestion; it cannot create a watch.
    try:
        q,kind,side,fmt=search_filters(params.get('q',''),params.get('kind','all'),params.get('side','all'),params.get('format','all'))
    except ValueError:
        return {}
    choices=[key for key,(domain,direction,*_) in INTENTS.items() if domain==kind and (side=='all' or side==direction)]
    # Do not assume which side the member wants when both sides are selected.
    intent=choices[0] if len(choices)==1 else None
    initial={'skill':q}
    if intent:
        initial['intent']=[intent]
        if fmt in FORMATS[INTENTS[intent][0]]:
            initial['fmt']=fmt
    return initial

@transaction.atomic
def watch_rows(actor):
    lock_members(actor)
    return [{'id':row.pk,'skill':row.skill.name,'intent_label':WATCH_LABELS[row.intent],'format_label':WATCH_FORMATS[row.format]}
            for row in MarketSubscription.objects.filter(member_id=actor).select_related('skill').order_by('pk')[:20]]

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def interests(request):
    actor=actor_id(request)
    if actor is None: return denied()
    form=MultiWatchForm(request.POST if request.method=='POST' else None,initial=watch_initial(request.GET))
    if request.method=='POST' and form.is_valid():
        try: subscribe_many(actor,**form.cleaned_data)
        except Rejected: form.add_error(None,'Не удалось включить уведомления. Проверьте параметры и лимит в 20 интересов.')
        else:
            issue(request,actor,'interests','saved')
            return redirect(reverse('interests')+'?status=saved')
    try: rows=watch_rows(actor)
    except Rejected: return denied()
    return render(request,'spike/interests.html',{'form':form,'watches':rows,'operation_receipt':consume(request,actor,'interests')})

@never_cache
@csrf_protect
@require_POST
def delete_watch(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: unsubscribe(actor,pk)
    except Rejected: return denied()
    if request.POST.get('section')=='interests':
        issue(request,actor,'interests','removed')
        return redirect(reverse('interests')+'?status=removed')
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
