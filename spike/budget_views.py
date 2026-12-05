from datetime import date
from decimal import Decimal
from django import forms
from django.shortcuts import render,redirect
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .budget import FIELDS,LABELS,MAX_AMOUNT,valid_period,page as load_page,propose,decide

class BudgetForm(forms.Form):
    period=forms.DateField(label='Первый день планового месяца',widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key in FIELDS: self.fields[key]=forms.DecimalField(min_value=0,max_value=Decimal(MAX_AMOUNT)/100,decimal_places=2,max_digits=12,label=LABELS[key]+' (₽)')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: period=date.fromisoformat(request.GET.get('period',''))
    except ValueError: period=timezone.localdate().replace(day=1)
    if not valid_period(period): period=timezone.localdate().replace(day=1)
    try: data=load_page(actor,period,request.GET.get('page',1))
    except Rejected: return denied()
    if request.method=='POST' and not data['admin']: return denied()
    latest=data.pop('selected')
    initial={'period':period,'revision':latest.revision if latest else 0,**{k:Decimal(getattr(latest,k))/100 if latest else 0 for k in FIELDS}}
    form=BudgetForm(request.POST if request.method=='POST' else None,initial=initial) if data['admin'] else None
    status=200
    if request.method=='POST' and form.is_valid():
        try: propose(actor,form.cleaned_data['period'],form.cleaned_data['revision'],{k:int(form.cleaned_data[k]*100) for k in FIELDS})
        except Rejected:
            form.add_error(None,'Проверьте месяц, версию и суммы. Предыдущий проект должен быть рассмотрен.')
            status=409
        else: return redirect('budget')
    return render(request,'spike/budget.html',{**data,'form':form},status=status)

@never_cache
@csrf_protect
@require_POST
def action(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: decide(actor,pk,request.POST.get('action'),request.POST.get('reason'))
    except Rejected: return denied()
    return redirect('budget')
