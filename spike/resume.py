"""Private server-side resume draft, with atomic revision-checked publication."""
from urllib.parse import urlsplit
from django import forms
from django.forms import formset_factory
from django.db import transaction
from django.utils import timezone
from .models import Profile,ResumeDraft
from .account import ProfileForm,profile_initial,save_profile,StaleProfile,normalized_skills
from .services import Rejected,lock_members

MAX_ROWS=10
TITLES=['Основное','Опыт работы','Образование','Навыки и портфолио','Предпросмотр']

class Basics(forms.Form):
    display_name=forms.CharField(max_length=120,required=False,label='Имя и фамилия')
    headline=forms.CharField(max_length=120,label='Профессия или желаемая должность')
    work_format=forms.ChoiceField(choices=[('','Не указан'),('remote','Удалённо'),('onsite','В офисе / очно'),('hybrid','Гибрид')],required=False,label='Формат работы')
    region=forms.CharField(max_length=120,required=False,label='Город')
    desired_salary=forms.IntegerField(min_value=0,max_value=1000000000,required=False,label='Желаемая зарплата в месяц, ₽')
    summary=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Кратко о себе')
    def clean(self):
        data=super().clean()
        if data.get('work_format') in {'onsite','hybrid'} and not data.get('region','').strip():
            self.add_error('region','Укажите город для очной или гибридной работы.')
        return data

class Experience(forms.Form):
    company=forms.CharField(max_length=120,label='Компания')
    position=forms.CharField(max_length=120,label='Должность')
    start=forms.RegexField(r'^[0-9]{4}-(0[1-9]|1[0-2])$',max_length=7,label='Начало (ГГГГ-ММ)',widget=forms.TextInput(attrs={'placeholder':'2022-09'}))
    end=forms.RegexField(r'^[0-9]{4}-(0[1-9]|1[0-2])$',max_length=7,required=False,label='Окончание (ГГГГ-ММ)',widget=forms.TextInput(attrs={'placeholder':'2025-08'}))
    current=forms.BooleanField(required=False,label='Работаю сейчас')
    description=forms.CharField(max_length=1000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Обязанности и достижения')
    def clean(self):
        data=super().clean()
        start,end=data.get('start'),data.get('end')
        if start and (start<'1900-01' or start>timezone.localdate().strftime('%Y-%m')): self.add_error('start','Укажите корректный месяц начала.')
        if data.get('current') and end: self.add_error('end','Для текущей работы оставьте окончание пустым.')
        elif not data.get('current') and not end: self.add_error('end','Укажите окончание или «Работаю сейчас».')
        if start and end and (end<start or end>timezone.localdate().strftime('%Y-%m')): self.add_error('end','Проверьте период работы.')
        return data

class Education(forms.Form):
    institution=forms.CharField(max_length=160,label='Учебное заведение')
    specialty=forms.CharField(max_length=160,label='Специальность')
    year=forms.IntegerField(required=False,min_value=1900,max_value=2100,label='Год окончания')

class Project(forms.Form):
    title=forms.CharField(max_length=120,label='Название проекта')
    url=forms.CharField(max_length=500,label='Ссылка на работу')
    description=forms.CharField(max_length=500,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Краткое описание')
    def clean_url(self):
        value=self.cleaned_data['url']
        try:
            if any(ord(c)<33 or ord(c)==127 for c in value) or '\\' in value: raise ValueError()
            parts=urlsplit(value)
            if parts.scheme not in {'http','https'} or not parts.hostname or parts.username is not None or parts.password is not None: raise ValueError()
            parts.port
            forms.URLField(assume_scheme='https').run_validators(value)
        except (ValueError,forms.ValidationError): raise forms.ValidationError('Укажите полную ссылку http:// или https:// без логина и пароля.')
        return value

class Skills(forms.Form):
    skills=forms.CharField(max_length=600,required=False,label='Навыки через запятую')
    interests=forms.CharField(max_length=1000,required=False,widget=forms.Textarea(attrs={'rows':2}),label='Что хочу развивать')
    def clean_skills(self):
        return ', '.join(normalized_skills(self.cleaned_data['skills']))

class Visibility(forms.Form):
    discoverable=forms.BooleanField(required=False,label='Показывать резюме подтверждённым участникам')
    contact_opt_in=forms.BooleanField(required=False,label='Разрешить знакомства и приглашения')
    reputation_opt_in=forms.BooleanField(required=False,label='Показывать сводные оценки')
    recommendations_opt_in=forms.BooleanField(required=False,label='Подбирать мне публикации по навыкам')
    open_to_opportunities=forms.BooleanField(required=False,label='Открыт к возможностям на 30 дней')

def initial(actor):
    data=profile_initial(actor)
    p=Profile.objects.filter(member_id=actor).first()
    rev=data.pop('revision')
    data.update(resume_experience=p.resume_experience if p else [],resume_education=p.resume_education if p else [],resume_projects=p.resume_projects if p else [],desired_salary=p.desired_salary if p else None)
    return rev,data

@transaction.atomic
def load(actor):
    lock_members(actor)
    rev,data=initial(actor)
    draft=ResumeDraft.objects.filter(member_id=actor).first()
    return {'revision':draft.revision,'profile_revision':draft.profile_revision,'step':draft.step,'data':draft.data,'stale':draft.profile_revision!=rev} if draft else {'revision':0,'profile_revision':rev,'step':1,'data':data,'stale':False}

def formset(cls,rows,post,prefix):
    return formset_factory(cls,extra=1,max_num=MAX_ROWS,validate_max=True,absolute_max=MAX_ROWS,can_delete=True)(post,initial=rows,prefix=prefix)

def forms_for(step,data,post=None):
    if step==1: return Basics(post,initial=data),None,''
    if step==2: return None,formset(Experience,data.get('resume_experience',[]),post,'experience'),'resume_experience'
    if step==3: return None,formset(Education,data.get('resume_education',[]),post,'education'),'resume_education'
    if step==4: return Skills(post,initial=data),formset(Project,data.get('resume_projects',[]),post,'projects'),'resume_projects'
    return Visibility(post,initial=data),None,''

def cleaned_rows(fs):
    rows=[]
    for form in fs.forms:
        data=form.cleaned_data
        if data and not data.get('DELETE'):
            rows.append({k:v for k,v in data.items() if k!='DELETE'})
    return rows

@transaction.atomic
def save_step(actor,step,revision,profile_revision,post,action):
    lock_members(actor)
    state=load(actor)
    if revision!=state['revision'] or profile_revision!=state['profile_revision'] or state['stale']: raise StaleProfile('stale resume')
    if revision==0 and step!=1: raise Rejected('start with basics')
    allowed={1:{'next','save','preview'},2:{'next','save','add','preview'},3:{'next','save','add','preview'},4:{'next','save','add','preview'},5:{'save','publish'}}
    if action not in allowed.get(step,set()): raise Rejected('invalid action')
    form,fs,key=forms_for(step,state['data'],post)
    valid_form=form.is_valid() if form is not None else True
    valid_set=fs.is_valid() if fs is not None else True
    if fs is not None and valid_set:
        initial_count=len(state['data'].get(key,[]))
        if fs.initial_form_count()!=initial_count or fs.total_form_count()<initial_count:
            raise Rejected('invalid record count')
    if not valid_form or not valid_set: return state,form,fs,None
    data=dict(state['data'])
    if form is not None: data.update(form.cleaned_data)
    if fs is not None: data[key]=cleaned_rows(fs)
    if step==5 and action=='publish':
        # Validate all sections before writing any public data.
        basic=Basics(data)
        if not basic.is_valid(): form.add_error(None,'Проверьте основные сведения (шаг 1).');return state,form,fs,None
        if data.get('reputation_opt_in') and not data.get('discoverable'):
            form.add_error('discoverable','Для показа оценок включите видимость резюме.');return state,form,fs,None
        profile=ProfileForm(data|{'revision':profile_revision})
        if not profile.is_valid():
            form.add_error(None,'Проверьте настройки видимости и заполнение резюме.');return state,form,fs,None
        p=save_profile(actor,profile.cleaned_data)
        for key in ('resume_experience','resume_education','resume_projects','desired_salary'): setattr(p,key,data.get(key,[] if key!='desired_salary' else None))
        p.save(update_fields=['resume_experience','resume_education','resume_projects','desired_salary'])
        ResumeDraft.objects.filter(member_id=actor).delete()
        return state,form,fs,'published'
    next_step=5 if action=='preview' else min(5,step+1) if action=='next' else step
    ResumeDraft.objects.update_or_create(member_id=actor,defaults={'revision':revision+1,'profile_revision':profile_revision,'step':next_step,'data':data})
    return state,form,fs,'saved' if action=='save' else str(next_step)

@transaction.atomic
def discard(actor,revision):
    lock_members(actor)
    draft=ResumeDraft.objects.filter(member_id=actor).first()
    if not draft or draft.revision!=revision: raise StaleProfile('stale resume')
    draft.delete()
