"""Member-scoped authoring and workspace; synthetic architecture spike."""
from datetime import timedelta
from django import forms
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Profile, Skill, Listing, Application, Agreement
from .services import lock_members, Rejected
from .domains import DOMAINS
from .market_contract import LEGACY,INTENTS,FORMATS,LABELS as INTENT_LABELS,contract
from .rules import rules

LABELS={'work':'Работа','freelance':'Фриланс','learning':'Обучение'}
def normalized_skills(value):
    names=list(dict.fromkeys(' '.join(s.casefold().split()) for s in value.split(',') if s.strip()))
    if len(names)>20 or any(len(s)>120 for s in names):
        raise forms.ValidationError('До 20 навыков, каждый до 120 символов.')
    return names

class ProfileForm(forms.Form):
    headline=forms.CharField(max_length=120,label='Профессия или специализация')
    summary=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':4}),label='О себе')
    skills=forms.CharField(max_length=600,required=False,label='Навыки через запятую')
    discoverable=forms.BooleanField(required=False,label='Показывать профиль в поиске')
    recommendations_opt_in=forms.BooleanField(required=False,label='Подбирать мне публикации по моим навыкам')
    open_to_opportunities=forms.BooleanField(required=False,label='Открыт к возможностям на 30 дней')
    def clean_skills(self):
        return normalized_skills(self.cleaned_data['skills'])
    def clean(self):
        data=super().clean()
        if data.get('open_to_opportunities') and not data.get('discoverable'):
            self.add_error('discoverable','Для этого статуса включите видимость профиля.')
        return data

class ListingForm(forms.Form):
    kind=forms.ChoiceField(choices=list(LABELS.items()),label='Направление')
    intent=forms.ChoiceField(choices=[('', 'По умолчанию для направления'),*INTENT_LABELS.items()],required=False,label='Тип объявления')
    format=forms.ChoiceField(choices=[('unspecified','Не указан'),('remote','Удалённо'),('onsite','Очно'),('hybrid','Гибрид'),('course','Курс'),('mentoring','Наставничество')],required=False,label='Формат')
    price_text=forms.CharField(max_length=120,required=False,label='Оплата или бюджет')
    duration_text=forms.CharField(max_length=120,required=False,label='Сроки')
    title=forms.CharField(max_length=120,label='Название')
    description=forms.CharField(max_length=4000,widget=forms.Textarea(attrs={'rows':5}),label='Описание и условия')
    capacity=forms.IntegerField(min_value=1,max_value=100,label='Количество мест',initial=1)
    skills=forms.CharField(max_length=600,required=False,label='Нужные навыки через запятую')
    def clean_skills(self):
        return normalized_skills(self.cleaned_data['skills'])
    def clean(self):
        data=super().clean()
        kind=data.get('kind')
        if kind in DOMAINS:
            intent=data.get('intent') or LEGACY[kind]
            try: contract(kind,intent)
            except ValueError: self.add_error('intent','Тип не соответствует направлению.')
            if (data.get('format') or 'unspecified') not in FORMATS[kind]:
                self.add_error('format','Формат не соответствует направлению.')
        return data

@transaction.atomic
def profile_initial(actor):
    lock_members(actor)
    p=Profile.objects.filter(member_id=actor).first()
    if not p: return {}
    return {'headline':p.headline,'summary':p.summary,'discoverable':p.discoverable,'recommendations_opt_in':p.recommendations_opt_in,'open_to_opportunities':bool(p.discoverable and p.open_until and p.open_until>timezone.now()),
            'skills':', '.join(p.skills.order_by('name').values_list('name',flat=True))}

@transaction.atomic
def save_profile(actor,data):
    lock_members(actor)
    p,_=Profile.objects.update_or_create(member_id=actor,defaults={k:data[k] for k in ('headline','summary','discoverable')})
    p.recommendations_opt_in=bool(data.get('recommendations_opt_in',False))
    p.open_until=timezone.now()+timedelta(days=30) if data.get('open_to_opportunities') and p.discoverable else None
    p.save(update_fields=['open_until','recommendations_opt_in'])
    p.skills.set([Skill.objects.get_or_create(name=s)[0] for s in sorted(data['skills'])])
    return p

@transaction.atomic
def publish(actor,data):
    lock_members(actor)
    if data['kind'] not in DOMAINS:
        raise Rejected('invalid domain')
    kind=data['kind']; intent=data.get('intent') or LEGACY[kind]
    fmt=data.get('format') or 'unspecified'
    try: contract(kind,intent)
    except ValueError as exc: raise Rejected('invalid intent') from exc
    if fmt not in FORMATS[kind]: raise Rejected('invalid format')
    for key,maximum in [('title',120),('description',4000)]:
        value=data.get(key)
        if not isinstance(value,str) or not value.strip() or len(value)>maximum: raise Rejected('invalid publication text')
    if type(data.get('capacity')) is not int or not 1<=data['capacity']<=100: raise Rejected('invalid capacity')
    for key in ('price_text','duration_text'):
        if not isinstance(data.get(key,''),str) or len(data.get(key,''))>120: raise Rejected('invalid metadata')
    item=Listing.objects.create(owner_id=actor,kind=kind,intent=intent,format=fmt,title=data['title'].strip(),
        description=data['description'].strip(),capacity=data['capacity'],price_text=data.get('price_text','').strip(),
        duration_text=data.get('duration_text','').strip(),expires_at=timezone.now()+timedelta(days=rules().listing_days))
    item.skills.set([Skill.objects.get_or_create(name=s)[0] for s in sorted(data.get('skills',[]))])
    return item

@transaction.atomic
def workspace(actor):
    lock_members(actor)
    own=list(Listing.objects.filter(owner_id=actor).order_by('-pk').values('id','title','kind','intent','status','revision','expires_at','recurrence__revision','recurrence__interval_days','recurrence__next_due')[:50])
    for item in own:
        item['is_demand']=INTENTS[item['intent']][1]=='demand'
    incoming=list(Application.objects.filter(listing__owner_id=actor,member__active=True).order_by('-pk')
                  .values('id','listing__title','accepted','status','body','member_id')[:50])
    outgoing=list(Application.objects.filter(member_id=actor).order_by('-pk')
                  .values('id','listing__title','accepted','status','body')[:50])
    agreements=list(Agreement.objects.filter(Q(application__member_id=actor)|Q(application__listing__owner_id=actor))
                    .order_by('-pk').values('id','status','revision','application__listing__title')[:50])
    return {'own':own,'incoming':incoming,'outgoing':outgoing,'agreements':agreements}
