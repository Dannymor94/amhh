from django import forms
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .rules import BOUNDS,get_rules,update_rules,availability
from .views import actor_id,denied
from .services import Rejected

LABELS={'group_min':'Минимум участников группы','ticket_capacity':'Максимум открытых обращений на администратора',
        'initiative_daily':'Инициатив в сутки','ticket_daily':'Обращений в сутки',
        'listing_days':'Срок объявления (дни)','reminder_days':'Напоминание до истечения (дни)'}
class RulesForm(forms.Form):
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key,(lo,hi) in BOUNDS.items(): self.fields[key]=forms.IntegerField(min_value=lo,max_value=hi,label=LABELS[key])

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def settings_page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: current=get_rules(actor)
    except Rejected: return denied()
    form=RulesForm(request.POST if request.method=='POST' else None,initial={k:getattr(current,k) for k in ('revision',*BOUNDS)})
    if request.method=='POST' and form.is_valid():
        data=dict(form.cleaned_data)
        try: update_rules(actor,data.pop('revision'),data)
        except Rejected: form.add_error(None,'Настройки изменились или значения недопустимы. Обновите страницу.')
        else: return redirect('automation_rules')
    return render(request,'spike/editor.html',{'form':form,'heading':'Правила автоматизации'})

@never_cache
@csrf_protect
@require_POST
def available(request):
    actor=actor_id(request)
    if actor is None or request.POST.get('available') not in {'yes','no','release'}: return denied()
    try: availability(actor,request.POST['available']=='yes',release=request.POST['available']=='release')
    except Rejected: return denied()
    return redirect('support')
