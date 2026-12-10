"""Private professional dashboard; no publication of existing private reviews."""
from django.db import transaction
from django.db.models import Q,F,Case,When,Count,Avg,CharField,Exists,OuterRef
from django.utils import timezone
from .models import Profile,Listing,Application,Agreement,Review
from .services import lock_members,Rejected
from django import forms

ROLE_LABELS={'employer':'Работодатель','jobseeker':'Соискатель','client':'Заказчик','provider':'Исполнитель','teacher':'Преподаватель','learner':'Ученик'}

@transaction.atomic
def personal_profile(actor):
    lock_members(actor)
    person=Profile.objects.filter(member_id=actor).first()
    own=Listing.objects.filter(owner_id=actor)
    agreements=Agreement.objects.filter(Q(application__member_id=actor)|Q(application__listing__owner_id=actor))
    # Preserve bilateral review disclosure: even the recipient cannot see a
    # counterpart score before they have submitted their own review.
    submitted=Review.objects.filter(agreement_id=OuterRef('agreement_id'),author_id=actor)
    received=Review.objects.filter(agreement__in=agreements.filter(status='completed')).exclude(author_id=actor).filter(Exists(submitted))
    ratings=list(received.annotate(role=Case(When(agreement__application__listing__owner_id=actor,then=F('agreement__owner_role')),default=F('agreement__applicant_role'),output_field=CharField())).values('role').annotate(count=Count('pk'),average=Avg('score')).order_by('role'))
    for rating in ratings: rating['label']=ROLE_LABELS.get(rating['role'],'Сотрудничество')
    return {'person':person,'skills':list(person.skills.order_by('name').values_list('name',flat=True)[:20]) if person else [],
        'active_count':own.filter(status='active',moderation_hidden=False,expires_at__gt=timezone.now()).count(),
        'vacancies_count':own.filter(intent='hire',status='active',moderation_hidden=False,expires_at__gt=timezone.now()).count(),
        'incoming_count':Application.objects.filter(listing__owner_id=actor,member__active=True,status='pending').count(),
        'outgoing_count':Application.objects.filter(member_id=actor).count(),
        'completed_count':agreements.filter(status='completed').count(),'ratings':ratings,'public_ratings':list(public_ratings({actor}).get(actor,{}).values())}

def public_ratings(member_ids):
    """Aggregates only, no text or identities; old private scores excluded."""
    if not member_ids: return {}
    eligible=Profile.objects.filter(member_id__in=member_ids,member__active=True,discoverable=True,moderation_hidden=False,reputation_opt_in=True).values('member_id')
    owner='agreement__application__listing__owner_id'
    applicant='agreement__application__member_id'
    reviews=Review.objects.filter(agreement__status='completed',aggregate_consent=True,author__active=True).filter(
        Q(author_id=F(owner))|Q(author_id=F(applicant))).annotate(
        recipient=Case(When(author_id=F(owner),then=F(applicant)),default=F(owner)),
        role=Case(When(author_id=F(owner),then=F('agreement__applicant_role')),default=F('agreement__owner_role'),output_field=CharField()))
    mutual=Review.objects.filter(agreement_id=OuterRef('agreement_id'),author_id=OuterRef('recipient'))
    rows=reviews.filter(recipient__in=eligible).filter(Exists(mutual)).values('recipient','role').annotate(count=Count('pk'),reviewers=Count('author_id',distinct=True),average=Avg('score')).filter(reviewers__gte=3).order_by('recipient','role')
    result={}
    for rating in rows:
        rating['label']=ROLE_LABELS.get(rating['role'],'Сотрудничество')
        result.setdefault(rating['recipient'],{})[rating['role']]={k:rating[k] for k in ('label','count','average')}
    return result

class EmployerCardForm(forms.Form):
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    employer_name=forms.CharField(max_length=120,label='Название компании')
    employer_about=forms.CharField(max_length=2000,required=False,widget=forms.Textarea(attrs={'rows':4}),label='О компании')
    discoverable=forms.BooleanField(required=False,label='Показывать мой профиль и карточку компании подтверждённым участникам')

@transaction.atomic
def employer_initial(actor):
    lock_members(actor)
    person=Profile.objects.filter(member_id=actor).first()
    return {'revision':person.revision,'employer_name':person.employer_name,'employer_about':person.employer_about,'discoverable':person.discoverable} if person else {'revision':0}

@transaction.atomic
def save_employer_card(actor,data):
    from .account import StaleProfile
    lock_members(actor)
    p=Profile.objects.filter(member_id=actor).first()
    expected=data.get('revision')
    if type(expected) is not int or expected!=(p.revision if p else 0): raise StaleProfile('stale profile')
    name=data.get('employer_name');about=data.get('employer_about','');visible=data.get('discoverable',False)
    if not isinstance(name,str) or not name.strip() or len(name)>120 or not isinstance(about,str) or len(about)>2000 or type(visible) is not bool: raise Rejected('invalid employer card')
    if p is None: p=Profile(member_id=actor,headline='Работодатель',revision=1)
    else: p.revision+=1
    suppress=p.discoverable and not visible
    p.employer_name=' '.join(name.split());p.employer_about=about.strip();p.discoverable=visible
    if not visible:
        p.open_until=None;p.contact_opt_in=False;p.reputation_opt_in=False
    p.save()
    if suppress:
        from .opportunity_map import suppress_snapshot
        suppress_snapshot(profiles=True)
    return p

@transaction.atomic
def employer_page(actor,pk,page=1):
    lock_members(actor)
    person=Profile.objects.filter(pk=pk,member__active=True).exclude(employer_name='').filter(Q(member_id=actor)|Q(discoverable=True,moderation_hidden=False)).first()
    if person is None: raise Rejected('not found')
    from .search import available_listings,decorate
    from .market_metadata import KEYS
    from .paging import page_rows
    rows,pager=page_rows(available_listings().filter(owner_id=person.member_id,intent='hire',company_name=person.employer_name).order_by('-pk').values('id','title','format','price_text',*KEYS),30,page)
    decorate(rows)
    return {'person':person,'own':person.member_id==actor,'vacancies':rows,'pager':pager,'rating':public_ratings({person.member_id}).get(person.member_id,{}).get('employer')}
