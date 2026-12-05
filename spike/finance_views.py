from datetime import date
from decimal import Decimal
from django import forms
from django.shortcuts import render,redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .finance import FIELDS,MAX_AMOUNT,valid_period,reports,publish,revisions
from .services import Rejected
from .views import actor_id,denied

LABELS={'opening_kopecks':'Резерв на начало месяца, ₽','donations_kopecks':'Пожертвования за месяц, ₽','expenses_kopecks':'Расходы за месяц, ₽','monthly_cost_kopecks':'Ожидаемые расходы за один месяц, ₽ (0 — неизвестно)'}
class FinanceForm(forms.Form):
    period=forms.DateField(widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}),label='Первый день отчётного месяца')
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        for key in FIELDS:
            self.fields[key]=forms.DecimalField(min_value=0,max_value=Decimal(MAX_AMOUNT)/100,decimal_places=2,max_digits=12,label=LABELS[key])

def selected_period(request):
    raw=request.GET.get('period','')
    try: period=date.fromisoformat(raw)
    except ValueError: period=timezone.now().date().replace(day=1)
    return period if valid_period(period) else timezone.now().date().replace(day=1)

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    period=selected_period(request)
    try: data=reports(actor,period,request.GET.get('page',1))
    except Rejected: return denied()
    if request.method=='POST' and not data['can_publish']: return denied()
    row=data.pop('selected')
    initial={'period':period,'revision':row.revision if row else 0}
    if row: initial.update({k:Decimal(getattr(row,k))/100 for k in FIELDS})
    form=FinanceForm(request.POST if request.method=='POST' else None,initial=initial) if data['can_publish'] else None
    status=200
    if request.method=='POST' and form.is_valid():
        values={k:int(form.cleaned_data[k]*100) for k in FIELDS}
        try: publish(actor,form.cleaned_data['period'],form.cleaned_data['revision'],values)
        except Rejected:
            form.add_error(None,'Не удалось опубликовать: проверьте месяц, суммы и актуальную версию отчёта.')
            status=409
        else: return redirect(reverse('finance',query={'period':form.cleaned_data['period'].isoformat()}))
    return render(request,'spike/finance.html',{**data,'form':form,'period':period},status=status)

@never_cache
@require_GET
def history(request,period):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=revisions(actor,date.fromisoformat(period),request.GET.get('page',1))
    except (ValueError,Rejected): return denied()
    return render(request,'spike/finance_history.html',{'rows':rows,'pager':pager,'period':period})


@never_cache
@csrf_protect
@require_POST
def review(request,pk):
    from .finance import review_report
    actor=actor_id(request)
    if actor is None: return denied()
    try: review_report(actor,pk,request.POST.get('decision'),request.POST.get('reason'))
    except Rejected: return denied()
    return redirect('finance')
