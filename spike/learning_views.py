from django import forms
from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .learning import create,change,detail,RetryGroup

class GroupForm(forms.Form):
    title=forms.CharField(max_length=120,label='Название группы')
    topic=forms.CharField(max_length=120,required=False,label='Общая тема или компетенция')
    description=forms.CharField(max_length=2000,label='Программа и условия участия',widget=forms.Textarea(attrs={'rows':4}))
    capacity=forms.IntegerField(min_value=2,max_value=100,initial=10,label='Количество мест')
    start_on=forms.DateField(label='Первый день',widget=forms.DateInput(attrs={'type':'date'}))
    end_on=forms.DateField(label='Последний день',widget=forms.DateInput(attrs={'type':'date'}))
    schedule=forms.CharField(max_length=240,label='Дни, время и часовой пояс (без личных адресов)')

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def new(request):
    actor=actor_id(request)
    if actor is None: return denied()
    topic=''
    if request.method=='GET' and request.GET.get('topic'):
        from .opportunity_map import skill_map
        supplied=request.GET['topic']
        data=skill_map(actor)
        if not any(r['group_candidate'] and r['name']==supplied for r in data['rows']): return denied()
        topic=supplied
    from .rules import rules
    minimum=max(2,rules().group_min)
    form=GroupForm(request.POST if request.method=='POST' else None,initial={'topic':topic,'capacity':max(10,minimum)})
    form.fields['capacity'].min_value=minimum
    form.fields['capacity'].widget.attrs['min']=minimum
    form.fields['capacity'].help_text=f'Минимум для старта группы: {minimum} участников.'
    if request.method=='POST' and form.is_valid():
        try: group=create(actor,**form.cleaned_data)
        except Rejected: form.add_error(None,'Проверьте даты, минимальный размер группы и число активных групп.')
        else: return redirect('learning_detail',pk=group.pk)
    return render(request,'spike/editor.html',{'form':form,'heading':'Новая учебная группа','market_kind':'learning'})

@never_cache
@require_GET
def page(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=detail(actor,pk)
    except Rejected: return denied()
    return render(request,'spike/learning_detail.html',data)

def number(value):
    if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>19 or not 1<=int(value)<=9223372036854775807: raise ValueError('invalid number')
    return int(value)

@never_cache
@csrf_protect
@require_POST
def action(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        participant=number(request.POST['participant']) if 'participant' in request.POST else None
        change(actor,pk,number(request.POST.get('revision')),request.POST.get('action'),participant)
    except RetryGroup:
        # Re-authorize the current detail before showing any new state.
        try: data=detail(actor,pk)
        except Rejected: return denied()
        return render(request,'spike/learning_detail.html',{**data,'retry_required':True},status=409)
    except (ValueError,Rejected): return denied()
    return redirect('learning_detail',pk=pk)


@never_cache
@require_GET
def index(request):
    from .learning import catalog
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=catalog(actor,request.GET.get('mode','open'),request.GET.get('q',''),request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/learning_catalog.html',data)
