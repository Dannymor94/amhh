"""Member-scoped authoring and workspace; synthetic architecture spike."""
from datetime import timedelta
from uuid import UUID,uuid4
import hashlib,json
from django import forms
from django.db import transaction
from django.db.models import Q, Exists, OuterRef, Count, F, Case, When, Value, IntegerField
from django.utils import timezone
from .models import Profile, Skill, Listing, Application, Agreement
from .services import lock_members, Rejected,require_publication_room
from .domains import DOMAINS
from .market_contract import LEGACY,INTENTS,FORMATS,LABELS as INTENT_LABELS,contract
from .rules import rules
from .market_metadata import MODES,UNITS,KEYS,DEFAULTS,metadata,MAX_AMOUNT

LABELS={'work':'Работа','freelance':'Фриланс','learning':'Обучение'}
def normalized_skills(value):
    names=list(dict.fromkeys(' '.join(s.casefold().split()) for s in value.split(',') if s.strip()))
    if len(names)>20 or any(len(s)>120 for s in names):
        raise forms.ValidationError('До 20 навыков, каждый до 120 символов.')
    return names

class StaleProfile(Rejected):
    pass

class ProfileForm(forms.Form):
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    display_name=forms.CharField(max_length=120,required=False,label='Имя для профессионального профиля')
    headline=forms.CharField(max_length=120,label='Профессия или специализация')
    summary=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':4}),label='О себе')
    experience=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':4}),label='Опыт работы: организация, должность, период, достижения')
    education=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Образование: учебное заведение, специальность, год')
    portfolio=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Портфолио: примеры работ (без чужих персональных данных)')
    work_format=forms.ChoiceField(choices=[('','Не указан'),('remote','Удалённо'),('onsite','Очно'),('hybrid','Гибрид')],required=False,label='Предпочтительный формат работы')
    interests=forms.CharField(max_length=1000,required=False,widget=forms.Textarea(attrs={'rows':3}),label='Что хочу развивать')
    region=forms.CharField(max_length=120,required=False,label='Город или регион (необязательно, без адреса)')
    contact_opt_in=forms.BooleanField(required=False,label='Разрешить личные запросы на знакомство')
    skills=forms.CharField(max_length=600,required=False,label='Навыки через запятую')
    discoverable=forms.BooleanField(required=False,label='Показывать профиль в поиске')
    reputation_opt_in=forms.BooleanField(required=False,label='Показывать мои сводные оценки подтверждённым участникам')
    recommendations_opt_in=forms.BooleanField(required=False,label='Подбирать мне публикации по моим навыкам')
    open_to_opportunities=forms.BooleanField(required=False,label='Открыт к возможностям на 30 дней')
    def clean_skills(self):
        return normalized_skills(self.cleaned_data['skills'])
    def clean(self):
        data=super().clean()
        if data.get('open_to_opportunities') and not data.get('discoverable'):
            self.add_error('discoverable','Для этого статуса включите видимость профиля.')
        if data.get('work_format') in {'onsite','hybrid'} and not data.get('region','').strip():
            self.add_error('region','Укажите город для очной или гибридной работы.')
        if data.get('contact_opt_in') and not data.get('discoverable'):
            self.add_error('discoverable','Для запросов включите видимость профиля.')
        return data

class ListingForm(forms.Form):
    allow_missing_city=False
    publish_nonce=forms.UUIDField(widget=forms.HiddenInput,initial=uuid4)
    kind=forms.ChoiceField(choices=list(LABELS.items()),label='Направление')
    intent=forms.ChoiceField(choices=[('', 'По умолчанию для направления'),*INTENT_LABELS.items()],required=False,label='Тип объявления')
    format=forms.ChoiceField(choices=[('unspecified','Не указан'),('remote','Удалённо'),('onsite','Очно'),('hybrid','Гибрид'),('course','Курс'),('mentoring','Наставничество')],required=False,label='Формат')
    region=forms.CharField(max_length=120,required=False,label='Город (для очной работы и гибрида обязателен)')
    pay_mode=forms.ChoiceField(choices=[('unspecified','Не указано'),('negotiable','По договорённости'),('free','Без оплаты'),('fixed','Фиксированная сумма'),('range','Диапазон')],required=False,label='Условия оплаты')
    pay_unit=forms.ChoiceField(choices=list(UNITS.items()),required=False,label='Единица оплаты')
    pay_min=forms.IntegerField(min_value=0,max_value=MAX_AMOUNT,required=False,label='Сумма от, ₽')
    pay_max=forms.IntegerField(min_value=0,max_value=MAX_AMOUNT,required=False,label='Сумма до, ₽')
    price_text=forms.CharField(max_length=120,required=False,label='Дополнительные условия оплаты или бюджета')
    duration_text=forms.CharField(max_length=120,required=False,label='Сроки')
    company_name=forms.CharField(max_length=120,required=False,label='Название компании или работодателя (необязательно)')
    title=forms.CharField(max_length=120,label='Название')
    description=forms.CharField(max_length=4000,widget=forms.Textarea(attrs={'rows':5}),label='Описание и условия')
    capacity=forms.IntegerField(min_value=1,max_value=100,label='Количество мест или договорённостей',initial=1)
    skills=forms.CharField(max_length=600,required=False,label='Нужные навыки через запятую')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        # Present existing equal-bound amounts as a single amount; persisted contract is unchanged.
        if not self.is_bound and self.initial.get('pay_mode')=='range' and self.initial.get('pay_min') and self.initial.get('pay_min')==self.initial.get('pay_max'):
            self.initial=dict(self.initial,pay_mode='fixed',pay_max=None)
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
        if not self.allow_missing_city and data.get('format') in {'onsite','hybrid'} and not data.get('region','').strip():
            self.add_error('region','Укажите город для очного или гибридного формата.')
        if data.get('pay_mode')=='fixed':
            low,high=data.get('pay_min'),data.get('pay_max')
            if low and high in (None,0,low):
                data.update(pay_mode='range',pay_max=low)
            else:
                self.add_error('pay_max','Для фиксированной суммы укажите одну положительную сумму.')
        try: metadata(data)
        except ValueError: self.add_error('pay_mode','Для суммы укажите единицу и корректный диапазон; для других условий оставьте суммы пустыми.')
        return data

def vacancy_fields(form):
    """Same publication fields and validation; contextual labels only."""
    labels={'title':'Название должности','description':'Описание вакансии','capacity':'Количество сотрудников','skills':'Навыки через запятую',
        'pay_mode':'Условия зарплаты','pay_unit':'Период оплаты','pay_min':'Зарплата от, ₽','pay_max':'Зарплата до, ₽',
        'price_text':'Дополнительные условия оплаты','duration_text':'График и сроки'}
    for key,label in labels.items(): form.fields[key].label=label
    form.fields['format'].choices=[(key,label) for key,label in form.fields['format'].choices if key in FORMATS['work']]
    form.fields['description'].widget.attrs['placeholder']='Задачи, требования к кандидату, условия работы'
    return form

class VacancyForm(ListingForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        vacancy_fields(self)
        self.fields['kind'].widget=forms.HiddenInput()
        self.fields['intent'].widget=forms.HiddenInput()
    def clean(self):
        data=super().clean()
        if data.get('kind')!='work' or data.get('intent')!='hire':
            raise forms.ValidationError('Эта форма предназначена только для вакансий.')
        return data

def job_search_fields(form):
    labels={'title':'Желаемая должность','description':'О себе и желаемой работе','capacity':'Количество возможных договорённостей','skills':'Мои навыки через запятую',
        'pay_mode':'Ожидания по оплате','pay_unit':'Период оплаты','pay_min':'Желаемая зарплата от, ₽','pay_max':'Желаемая зарплата до, ₽',
        'price_text':'Дополнительные условия оплаты','duration_text':'График и сроки'}
    for key,label in labels.items(): form.fields[key].label=label
    form.fields['format'].choices=[(key,label) for key,label in form.fields['format'].choices if key in FORMATS['work']]
    form.fields['description'].widget.attrs['placeholder']='Опыт, задачи, которые готовы выполнять, пожелания к работе'
    return form

class JobSearchForm(ListingForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        job_search_fields(self)
        self.fields['kind'].widget=forms.HiddenInput()
        self.fields['intent'].widget=forms.HiddenInput()
    def clean(self):
        data=super().clean()
        if data.get('kind')!='work' or data.get('intent')!='seek_job':
            raise forms.ValidationError('Эта форма предназначена для поиска работы.')
        return data

def freelance_fields(form,intent):
    request=intent=='seek_service'
    labels={'title':'Название заказа' if request else 'Название услуги',
        'description':'Задача и ожидаемый результат' if request else 'Что я предлагаю и какой результат',
        'capacity':'Количество исполнителей' if request else 'Количество доступных заказов',
        'skills':'Необходимые навыки через запятую' if request else 'Мои навыки через запятую',
        'pay_mode':'Условия бюджета' if request else 'Условия оплаты',
        'pay_unit':'Единица оплаты','pay_min':'Бюджет от, ₽' if request else 'Стоимость от, ₽',
        'pay_max':'Бюджет до, ₽' if request else 'Стоимость до, ₽',
        'price_text':'Дополнительные условия оплаты','duration_text':'Сроки выполнения'}
    for key,label in labels.items(): form.fields[key].label=label
    form.fields['format'].choices=[(key,label) for key,label in form.fields['format'].choices if key in FORMATS['freelance']]
    form.fields['description'].widget.attrs['placeholder']='Что нужно сделать, какой результат ожидается, требования' if request else 'Что умею, что входит в услугу, примеры опыта'
    return form

class FreelanceForm(ListingForm):
    def __init__(self,*args,freelance_intent,**kwargs):
        super().__init__(*args,**kwargs)
        self.freelance_intent=freelance_intent
        freelance_fields(self,freelance_intent)
        self.fields['kind'].widget=forms.HiddenInput()
        self.fields['intent'].widget=forms.HiddenInput()
    def clean(self):
        data=super().clean()
        if data.get('kind')!='freelance' or data.get('intent')!=self.freelance_intent:
            raise forms.ValidationError('Тип объявления не соответствует выбранному сценарию фриланса.')
        return data

def learning_fields(form,intent):
    request=intent=='seek_learning'
    labels={'title':'Чему хочу научиться' if request else 'Название обучения',
        'description':'Цель обучения и пожелания' if request else 'Программа и результат обучения',
        'capacity':'Количество возможных договорённостей' if request else 'Количество учеников',
        'skills':'Темы и навыки через запятую',
        'pay_mode':'Условия оплаты','pay_unit':'Единица оплаты','pay_min':'Сумма от, ₽',
        'pay_max':'Сумма до, ₽','price_text':'Дополнительные условия оплаты','duration_text':'График и длительность'}
    for key,label in labels.items(): form.fields[key].label=label
    form.fields['format'].choices=[(key,label) for key,label in form.fields['format'].choices if key in FORMATS['learning']]
    form.fields['description'].widget.attrs['placeholder']='Что хотите освоить и какой результат нужен' if request else 'Для кого обучение, программа, формат, ожидаемый результат'
    return form

class LearningListingForm(ListingForm):
    def __init__(self,*args,learning_intent,**kwargs):
        super().__init__(*args,**kwargs)
        self.learning_intent=learning_intent
        learning_fields(self,learning_intent)
        self.fields['kind'].widget=forms.HiddenInput()
        self.fields['intent'].widget=forms.HiddenInput()
    def clean(self):
        data=super().clean()
        if data.get('kind')!='learning' or data.get('intent')!=self.learning_intent:
            raise forms.ValidationError('Тип объявления не соответствует выбранному сценарию обучения.')
        return data

@transaction.atomic
def profile_initial(actor):
    lock_members(actor)
    p=Profile.objects.filter(member_id=actor).first()
    if not p: return {'revision':0}
    return {'revision':p.revision,'reputation_opt_in':p.reputation_opt_in,'display_name':p.display_name,'education':p.education,'portfolio':p.portfolio,'work_format':p.work_format,'headline':p.headline,'summary':p.summary,'experience':p.experience,'interests':p.interests,'region':p.region,'contact_opt_in':p.contact_opt_in,'discoverable':p.discoverable,'recommendations_opt_in':p.recommendations_opt_in,'open_to_opportunities':bool(p.discoverable and p.open_until and p.open_until>timezone.now()),
            'skills':', '.join(p.skills.order_by('name').values_list('name',flat=True))}

@transaction.atomic
def save_profile(actor,data):
    lock_members(actor)
    # Member row lock serializes even concurrent first-profile creation.
    p=Profile.objects.filter(member_id=actor).first()
    expected=data.get('revision')
    if type(expected) is not int or expected!=(p.revision if p else 0):
        raise StaleProfile('stale profile')
    # A previously visible profile may have contributed to a daily aggregate.
    # Suppress only when visibility/open status/skills are withdrawn or changed.
    suppress=False
    if p is not None and p.discoverable and p.open_until is not None:
        previous=set(p.skills.values_list('name',flat=True))
        suppress=(not data['discoverable'] or not data.get('open_to_opportunities') or not previous.issubset(set(data['skills'])))
    if p is None: p=Profile(member_id=actor,revision=1)
    else: p.revision+=1
    for key in ('headline','summary','discoverable'): setattr(p,key,data[key])
    for key,limit in [('experience',2000),('interests',1000),('region',120),('display_name',120),('education',2000),('portfolio',2000)]:
        value=data.get(key,'')
        if not isinstance(value,str) or len(value)>limit: raise Rejected('invalid profile metadata')
        setattr(p,key,value.strip())
    work_format=data.get('work_format','')
    if work_format not in {'','remote','onsite','hybrid'}: raise Rejected('invalid work format')
    if work_format in {'onsite','hybrid'} and not p.region: raise Rejected('city required')
    p.work_format=work_format
    p.reputation_opt_in=bool(data.get('reputation_opt_in',False) and p.discoverable)
    p.contact_opt_in=bool(data.get('contact_opt_in',False) and p.discoverable)
    p.recommendations_opt_in=bool(data.get('recommendations_opt_in',False))
    p.open_until=timezone.now()+timedelta(days=30) if data.get('open_to_opportunities') and p.discoverable else None
    p.save()
    p.skills.set([Skill.objects.get_or_create(name=s)[0] for s in sorted(data['skills'])])
    if suppress:
        from .opportunity_map import suppress_snapshot
        suppress_snapshot(profiles=True)
    return p

def publication_payload(data):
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
    raw_skills=data.get('skills',[])
    if not isinstance(raw_skills,(list,tuple)) or len(raw_skills)>20 or any(not isinstance(x,str) or not x.strip() or len(x)>120 for x in raw_skills):
        raise Rejected('invalid skills')
    skills=sorted(set(' '.join(x.casefold().split()) for x in raw_skills))
    if any(len(x)>120 for x in skills): raise Rejected('invalid skills')
    payload={'kind':kind,'intent':intent,'format':fmt,'title':data['title'].strip(),
        'description':data['description'].strip(),'capacity':data['capacity'],'price_text':data.get('price_text','').strip(),
        'duration_text':data.get('duration_text','').strip()}
    company=data.get('company_name','')
    if not isinstance(company,str) or len(company)>120 or (company.strip() and intent!='hire'):
        raise Rejected('invalid employer name')
    payload['company_name']=' '.join(company.split())
    try: payload.update(metadata(data))
    except ValueError as exc: raise Rejected('invalid compensation or region') from exc
    return payload,skills

def require_city(fmt,region):
    if fmt in {'onsite','hybrid'} and not region.strip(): raise Rejected('city required')

@transaction.atomic
def publish(actor,data,draft=False):
    lock_members(actor)
    payload,skills=publication_payload(data)
    nonce=data.get('publish_nonce')
    if nonce is not None and not isinstance(nonce,UUID): raise Rejected('invalid publication nonce')
    if type(draft) is not bool: raise Rejected('invalid draft flag')
    digest_payload={**payload,'skills':skills}
    # Preserve pre-migration nonce digest for default metadata and an unnamed employer.
    if not payload['company_name']: digest_payload.pop('company_name')
    if all(payload[key]==value for key,value in DEFAULTS.items()):
        for key in KEYS: digest_payload.pop(key)
    if draft: digest_payload['draft']=True
    digest=hashlib.sha256(json.dumps(digest_payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if nonce is not None:
        existing=Listing.objects.filter(owner_id=actor,publish_nonce=nonce).first()
        if existing:
            if existing.publish_digest!=digest: raise Rejected('publication nonce conflict')
            return existing
    if not draft: require_city(payload['format'],payload['region'])
    # Guard accidental or abusive mass publication; existing records are not deleted.
    now=timezone.now()
    if draft:
        if Listing.objects.filter(owner_id=actor,status='draft').count()>=50: raise Rejected('draft limit')
    else: require_publication_room(actor,now)
    linked=bool(payload['company_name'] and Profile.objects.filter(member_id=actor,employer_name=payload['company_name']).exists())
    item=Listing.objects.create(owner_id=actor,**payload,employer_linked=linked,status='draft' if draft else 'active',publish_nonce=nonce,publish_digest=digest if nonce else '',
        expires_at=now+timedelta(days=rules().listing_days))
    item.skills.set([Skill.objects.get_or_create(name=x)[0] for x in skills])
    return item

@transaction.atomic
def workspace(actor,domain='all',pages=None,vacancy_id=None,freelance_id=None,publication_id=None,publication_only=False):
    from django.core.paginator import Paginator
    if domain not in {'all','work','freelance','learning'}: raise Rejected('invalid workspace direction')
    kinds=[domain] if domain!='all' else list(DOMAINS)
    lock_members(actor)
    now=timezone.now()
    from .search import available_listings, listings as visible_listings
    available=available_listings(now).filter(pk=OuterRef('listing_id'))
    visible=visible_listings(now).filter(pk=OuterRef('listing_id'))
    pages=pages or {}
    selected_vacancy=None
    if vacancy_id is not None:
        selected_vacancy=Listing.objects.filter(pk=vacancy_id,owner_id=actor,kind='work',intent='hire').values('id','title').first()
        if selected_vacancy is None or domain!='work': raise Rejected('not found')
    selected_freelance=None
    if freelance_id is not None:
        selected_freelance=Listing.objects.filter(pk=freelance_id,owner_id=actor,kind='freelance').values('id','title','intent').first()
        if selected_freelance is None or domain!='freelance' or selected_vacancy: raise Rejected('not found')
    selected_other=None
    if publication_id is not None:
        selected_other=Listing.objects.filter(pk=publication_id,owner_id=actor,intent__in=['seek_job','seek_learning','teach'],kind__in=kinds).values('id','title','intent','kind').first()
        if selected_other is None or domain!=selected_other['kind'] or selected_vacancy or selected_freelance: raise Rejected('not found')
    selected=selected_vacancy or selected_freelance or selected_other
    navigation={}
    def lane(name,rows):
        # Page each lane independently so completed history cannot bury open work.
        page=Paginator(rows,50).get_page(pages.get(name,1))
        navigation[name]={'number':page.number,'total':page.paginator.num_pages,
            'previous':page.previous_page_number() if page.has_previous() else None,
            'next':page.next_page_number() if page.has_next() else None}
        return list(page.object_list)
    own_rows=Listing.objects.filter(owner_id=actor,kind__in=kinds)
    if publication_only: own_rows=own_rows.exclude(intent='hire')
    own=lane('publications',own_rows.annotate(
        reserved=Count('application',filter=Q(application__accepted=True),distinct=True)).order_by('-pk').values(
        'id','title','kind','intent','status','moderation_hidden','revision','expires_at','capacity','reserved','recurrence__revision','recurrence__interval_days','recurrence__next_due'))
    for item in own:
        item['is_demand']=INTENTS[item['intent']][1]=='demand'
        item['free']=max(0,item['capacity']-item['reserved'])
    vacancy_rows=Listing.objects.filter(owner_id=actor,kind='work',intent='hire') if domain in {'all','work'} else Listing.objects.none()
    vacancies=lane('vacancies',vacancy_rows.annotate(
        reserved=Count('application',filter=Q(application__accepted=True),distinct=True),
        replies_count=Count('application',filter=Q(application__member__active=True),distinct=True),
        pending_count=Count('application',filter=Q(application__member__active=True,application__status='pending'),distinct=True),
        ongoing_count=Count('application',filter=Q(application__member__active=True,application__agreement__status__in=['active','amending','disputed']),distinct=True)
    ).order_by('-pk').values('id','title','status','moderation_hidden','expires_at','pay_mode','pay_unit','pay_min','pay_max','price_text','revision','capacity','reserved','replies_count','pending_count','ongoing_count'))
    from .market_metadata import label as compensation_label
    for vacancy in vacancies:
        vacancy['pay_label']=compensation_label(vacancy)
        vacancy['expired']=vacancy['expires_at']<=now
        vacancy['free']=max(0,vacancy['capacity']-vacancy['reserved'])
    reverse=Agreement.objects.filter(status__in=['active','amending','disputed'],
        application__member_id=actor,application__listing__owner_id=OuterRef('member_id'),
        application__listing__kind=OuterRef('listing__kind')).exclude(application__listing__intent=OuterRef('listing__intent'))
    incoming_rows=Application.objects.filter(listing__owner_id=actor,member__active=True,listing__kind__in=kinds)
    if selected: incoming_rows=incoming_rows.filter(listing_id=selected['id'])
    incoming=lane('incoming',incoming_rows.filter(status='pending')
                  .annotate(available=Exists(available),reverse_open=Exists(reverse)).order_by('-pk')
                  .values('id','listing__title','listing__kind','accepted','status','body','member_id','available','reverse_open','listing_content_revision','listing__content_revision','hiring_stage'))
    incoming_history=lane('incoming_history',incoming_rows.exclude(status='pending').order_by('-pk')
                  .values('id','listing__title','listing__kind','accepted','status','body','member_id'))
    if selected:
        # Match existing profile_detail read policy; no private fields or usernames.
        candidate_ids={item['member_id'] for item in incoming+incoming_history}
        profiles={row['member_id']:row for row in Profile.objects.filter(
            member_id__in=candidate_ids,member__active=True,discoverable=True,moderation_hidden=False
        ).values('id','member_id','headline','display_name')}
        for item in incoming+incoming_history:
            item['candidate_profile']=profiles.get(item['member_id'])
    outgoing=lane('outgoing',Application.objects.filter(member_id=actor,listing__kind__in=kinds).annotate(
        listing_visible=Exists(visible),listing_available=Exists(available),
        action_first=Case(When(Q(status='pending') & ~Q(listing_content_revision=F('listing__content_revision')),then=Value(0)),When(status='pending',then=Value(1)),When(status='accepted',agreement__status__in=['active','amending','disputed'],then=Value(2)),default=Value(3),output_field=IntegerField())).order_by('action_first','-pk')
                  .values('id','listing_id','listing__title','listing__kind','listing__intent','accepted','status','body','listing_content_revision','listing__content_revision','listing_visible','listing_available','agreement__id','agreement__status'))
    agreements=Agreement.objects.filter(Q(application__member_id=actor)|Q(application__listing__owner_id=actor),
        application__listing__kind__in=kinds).order_by('-pk').values('id','status','revision','application__listing__title','application__listing__kind')
    if selected: agreements=agreements.filter(application__listing_id=selected['id'])
    ongoing=lane('agreements',agreements.filter(status__in=['active','amending','disputed']))
    finished=lane('finished',agreements.filter(status__in=['completed','cancelled']))
    outgoing_needs_action=Application.objects.filter(member_id=actor,status='pending',listing__kind__in=kinds).filter(Exists(visible),Exists(available)).exclude(listing_content_revision=F('listing__content_revision')).exists()
    hiring_counts={}
    if selected_vacancy:
        hiring_counts={r['hiring_stage']:r['n'] for r in incoming_rows.filter(status='pending').values('hiring_stage').annotate(n=Count('pk'))}
        hiring_counts['accepted']=incoming_rows.filter(status='accepted').count()
        hiring_counts['rejected']=incoming_rows.filter(status='rejected').count()

    return {'hiring_counts':hiring_counts,'outgoing_needs_action':outgoing_needs_action,'vacancies':vacancies,'selected_vacancy':selected_vacancy,'selected_freelance':selected_freelance,'selected_other':selected_other,'selected_publication':selected,'own':own,'incoming':incoming,'incoming_history':incoming_history,'outgoing':outgoing,'agreements':ongoing+finished,'domain':domain,
            'ongoing':ongoing,'finished':finished,'navigation':navigation}


class ListingEditForm(ListingForm):
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    publish_nonce=None
    kind=None
    intent=None

@transaction.atomic
def listing_initial(actor,pk):
    lock_members(actor)
    item=Listing.objects.filter(pk=pk,owner_id=actor).first()
    if not item: raise Rejected('not found')
    return {k:getattr(item,k) for k in ('moderation_hidden','status','revision','kind','intent','format','title','description','capacity','price_text','duration_text','company_name',*KEYS)}|{'skills':', '.join(item.skills.order_by('name').values_list('name',flat=True))}

@transaction.atomic
def update_listing(actor,pk,data):
    lock_members(actor)
    item=Listing.objects.select_for_update().filter(pk=pk,owner_id=actor).first()
    if not item or type(data.get('revision')) is not int or data['revision']!=item.revision:
        raise Rejected('stale or forbidden')
    if item.status not in {'active','archived','draft'}:
        raise Rejected('invalid lifecycle')
    # An initiative's listing must continue to represent its approved task.
    from .models import Initiative
    if Initiative.objects.filter(listing=item).exists():
        raise Rejected('initiative task immutable')
    payload,skills=publication_payload(data|{'kind':item.kind,'intent':item.intent})
    if item.status!='draft': require_city(payload['format'],payload['region'])
    previous=list(item.skills.order_by('name').values_list('name',flat=True))
    if all(getattr(item,k)==v for k,v in payload.items()) and previous==skills:
        return item
    # Until a versioned agreement metadata snapshot exists, keep publications
    # with accepted replies immutable. New scope goes in a new publication.
    if Application.objects.filter(listing=item,accepted=True).exists():
        raise Rejected('accepted agreements require immutable publication')
    linked=item.employer_linked if payload['company_name']==item.company_name else bool(payload['company_name'] and Profile.objects.filter(member_id=actor,employer_name=payload['company_name']).exists())
    for key,value in payload.items(): setattr(item,key,value)
    item.employer_linked=linked
    item.revision+=1
    item.content_revision+=1
    item.save(update_fields=[*payload,'employer_linked','revision','content_revision'])
    item.skills.set([Skill.objects.get_or_create(name=s)[0] for s in skills])
    from .opportunity_map import suppress_snapshot
    if item.status=='active': suppress_snapshot(markets=True)
    return item
