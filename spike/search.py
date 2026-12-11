"""Bounded opt-in discovery, Russian stemming and a tiny explicit synonym dictionary."""
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db import transaction
from django.db.models import Q, Case, When, Value, BooleanField, Count, F
from django.utils import timezone
from .domains import DOMAINS
from .market_contract import INTENTS,LABELS,contract
from .models import Listing, Profile, Application, Skill, Agreement, FavoriteListing
from .services import lock_members, Rejected
from .paging import page_rows
from .market_metadata import KEYS,metadata,filter_listings,label

SYNONYM_GROUPS = (
    ('программист','разработчик'),
    ('видеомонтаж','монтаж видео'),
)
DIRECTORIES={'people','open','candidates','providers','teachers'}
MAX_QUERY = 120
LIMIT = 30
FORMAT_LABELS={'unspecified':'','remote':'Удалённо','onsite':'Очно','hybrid':'Гибрид','course':'Курс','mentoring':'Наставничество'}

def decorate(rows):
    by_id={row['id']:row for row in rows}
    for row in rows:
        row['format_label']=FORMAT_LABELS.get(row['format'],'')
        row['pay_label']=label(row)
        row['skills']=[]
    for item in Listing.skills.through.objects.filter(listing_id__in=by_id).select_related('skill').order_by('skill__name','skill_id'):
        if len(by_id[item.listing_id]['skills'])<20: by_id[item.listing_id]['skills'].append(item.skill.name)
    return rows

def expanded(q):
    normalized = ' '.join(q.casefold().split())
    return next((g for g in SYNONYM_GROUPS if normalized in g), (normalized,))

def fts(terms):
    query = SearchQuery(terms[0],config='russian',search_type='plain')
    for term in terms[1:]:
        query |= SearchQuery(term,config='russian',search_type='plain')
    return query

def listings(now=None):
    return Listing.objects.filter(owner__active=True,moderation_hidden=False,status='active',expires_at__gt=now or timezone.now(),kind__in=DOMAINS)

def available_listings(now=None):
    return listings(now).annotate(reserved=Count('application',filter=Q(application__accepted=True),distinct=True)).filter(reserved__lt=F('capacity'))

def search_filters(q,kind,side,fmt):
    if not isinstance(q,str) or len(q)>MAX_QUERY or kind not in {'all',*DIRECTORIES,*DOMAINS}: raise ValueError('invalid search')
    if side not in {'all','demand','offer'}: raise ValueError('invalid side')
    if fmt not in {'all',*FORMAT_LABELS}: raise ValueError('invalid format')
    if kind in DIRECTORIES: side,fmt='all','all'
    elif kind=='learning' and fmt not in {'all','course','mentoring','unspecified'}: fmt='all'
    elif kind in {'work','freelance'} and fmt in {'course','mentoring'}: fmt='all'
    return q.strip(),kind,side,fmt

@transaction.atomic
def discover(actor,q='',kind='all',side='all',fmt='all',listing_page=1,profile_page=1,filters=None):
    lock_members(actor)
    q,kind,side,fmt=search_filters(q,kind,side,fmt)
    extra=metadata(filters or {},search=True)
    qs = filter_listings(available_listings(),extra)
    if fmt!='all': qs=qs.filter(format=fmt)
    if side!='all': qs=qs.filter(intent__in=[key for key,v in INTENTS.items() if v[1]==side])
    if kind in DOMAINS:
        qs = qs.filter(kind=kind)
    profiles = Profile.objects.filter(member__active=True,discoverable=True,moderation_hidden=False)
    if kind in {'providers','teachers'}:
        intent='offer_service' if kind=='providers' else 'teach'
        profiles=profiles.filter(member_id__in=available_listings().filter(intent=intent).values('owner_id'))
    if extra['region']: profiles=profiles.filter(region__iexact=extra['region'])
    now=timezone.now()
    if kind=='open': profiles=profiles.filter(open_until__gt=now)
    if kind=='candidates':
        # Explicit availability, not every discoverable professional.
        seeking=available_listings(now).filter(intent='seek_job').values('owner_id')
        profiles=profiles.filter(Q(open_until__gt=now)|Q(member_id__in=seeking))
    profiles=profiles.annotate(is_open=Case(When(open_until__gt=now,then=Value(True)),default=Value(False),output_field=BooleanField()))
    if q.strip():
        terms=expanded(q)
        query=fts(terms)
        listing_skill=Q()
        for term in terms:
            listing_skill |= Q(skills__name__iexact=term)
        qs=qs.annotate(document=SearchVector('title','description','company_name',config='russian')).filter(Q(document=query)|listing_skill).distinct()
        skill_filter=Q()
        for term in terms:
            skill_filter |= Q(skills__name__iexact=term)
        profiles=profiles.annotate(document=SearchVector('headline','summary','experience','education','portfolio','display_name','resume_experience','resume_education','resume_projects',config='russian')).filter(Q(document=query)|skill_filter).distinct()
    rows,listing_pager=([],None) if kind in DIRECTORIES else page_rows(qs.order_by('-id').values('id','kind','intent','format','title','description','capacity','reserved','price_text','duration_text','company_name','employer_linked','owner_id',*KEYS),LIMIT,listing_page)
    people,profile_pager=([],None) if kind in DOMAINS else page_rows(profiles.order_by('-id').values('id','headline','summary','is_open','region','display_name','work_format'),LIMIT,profile_page)
    decorate(rows)
    decorate_market_identity(rows,actor)
    from .avatars import public_ids
    photo_ids=public_ids(actor,[p['id'] for p in people],'person')
    for p in people:
        p['avatar_id']=p['id'] if p['id'] in photo_ids else None
        p['format_label']=FORMAT_LABELS.get(p['work_format'],'')
    saved=set(FavoriteListing.objects.filter(member_id=actor,listing_id__in=[r['id'] for r in rows]).values_list('listing_id',flat=True))
    for row in rows:
        row['favorite']=row['id'] in saved
        row['intent_label']=LABELS[row['intent']]
        row['free']=row['capacity']-row['reserved']
    return {
        'listings':rows,
        'profiles':people,'listing_pager':listing_pager,'profile_pager':profile_pager,
    }

@transaction.atomic
def visible_listing(actor,pk):
    lock_members(actor)
    row=Listing.objects.filter(pk=pk).filter(Q(owner_id=actor)|Q(owner__active=True,moderation_hidden=False,status='active',expires_at__gt=timezone.now())).values('id','kind','intent','format','title','description','capacity','owner_id','price_text','duration_text','content_revision','status','moderation_hidden','company_name','employer_linked',*KEYS).first()
    if row is None:
        raise Rejected('not found')
    owner=row['owner_id']
    decorate_market_identity([row],actor)
    row['own']=owner==actor
    row['favorite']=FavoriteListing.objects.filter(member_id=actor,listing_id=pk).exists()
    own_reply=Application.objects.filter(listing_id=pk,member_id=actor).values('id','status','listing_content_revision').first()
    row['needs_reconfirm']=bool(own_reply and own_reply['status']=='pending' and own_reply['listing_content_revision']!=row['content_revision'])
    row['application_id']=own_reply['id'] if own_reply else None
    row['applied']=own_reply is not None
    row['reply_status']=own_reply['status'] if own_reply else ''
    row['agreement_id']=Agreement.objects.filter(application__listing_id=pk,application__member_id=actor).values_list('pk',flat=True).first() if row['reply_status']=='accepted' else None
    row['free']=max(0,row['capacity']-Application.objects.filter(listing_id=pk,accepted=True).count())
    decorate([row])
    row['intent_label']=LABELS[row['intent']]
    row['matches']=matches_for_listing(pk,actor) if row['free'] else []
    return row

def decorate_market_identity(rows,actor):
    # Only public profile data on already-authorized listing results.
    if not rows: return
    owners={r['owner_id'] for r in rows}
    profiles={p['member_id']:p for p in Profile.objects.filter(member_id__in=owners,member__active=True,discoverable=True,moderation_hidden=False).values('id','member_id','display_name','headline')}
    companies={p['member_id']:p for p in Profile.objects.filter(member_id__in=owners,member__active=True,employer_discoverable=True,moderation_hidden=False).exclude(employer_name='').values('id','member_id','employer_name')}
    from .avatars import public_ids
    photo_ids=public_ids(actor,[p['id'] for p in profiles.values()],'person')
    logo_ids=public_ids(actor,[p['id'] for p in companies.values()],'company')
    counts={p['listing_id']:p['n'] for p in Application.objects.filter(listing_id__in=[r['id'] for r in rows],member__active=True).values('listing_id').annotate(n=Count('pk'))}
    from .professional import public_ratings
    ratings=public_ratings(owners)
    for r in rows:
        owner=r.pop('owner_id')
        p=profiles.get(owner)
        r['author_profile']=p
        company=companies.get(owner) if r['intent']=='hire' and r['employer_linked'] else None
        r['company_profile_id']=company['id'] if company else None
        r['company_avatar_id']=company['id'] if company and company['id'] in logo_ids else None
        r['author_avatar_id']=p['id'] if p and p['id'] in photo_ids else None
        r['current_company_name']=company['employer_name'] if company else ''
        r['rating']=ratings.get(owner,{}).get(INTENTS[r['intent']][2])
        r['replies_count']=counts.get(r['id'],0)

def matches_for_listing(pk,actor,now=None):
    # Caller must be inside atomic transaction and hold the active actor lock.
    # Limit candidates at DB level; rank by exact normalized skill intersections.
    seed=available_listings(now).filter(pk=pk).first()
    if seed is None: return []
    skill_ids=list(seed.skills.values_list('pk',flat=True))
    if not skill_ids: return []
    domain,side,_,_=contract(seed.kind,seed.intent)
    intents=[key for key,v in INTENTS.items() if v[0]==domain and v[1]!=side]
    candidates=available_listings(now).filter(kind=domain,intent__in=intents).exclude(owner_id=seed.owner_id).exclude(owner_id=actor)
    if seed.format!='unspecified':
        candidates=candidates.filter(format__in=['unspecified',seed.format])
    # Separate Count annotations with distinct=True prevent M2M fan-out.
    # Known incompatible regions for local work and known comparable budgets
    # must not be suggested; unknown metadata does not imply a match.
    if seed.format in {'onsite','hybrid'} and seed.region:
        candidates=candidates.filter(Q(region='')|Q(region__iexact=seed.region))
    if seed.pay_mode=='range':
        candidates=candidates.exclude(Q(pay_mode='range',pay_unit=seed.pay_unit)&(Q(pay_max__lt=seed.pay_min)|Q(pay_min__gt=seed.pay_max)))
    if seed.pay_mode=='free': candidates=candidates.exclude(pay_mode='range')
    if seed.pay_mode=='range': candidates=candidates.exclude(pay_mode='free')
    candidates=candidates.annotate(overlap=Count('skills',filter=Q(skills__in=skill_ids),distinct=True)).filter(overlap__gt=0)
    rows=list(candidates.order_by('-overlap','pk').values('id','title','intent','overlap')[:10])
    for row in rows:
        row['intent_label']=LABELS[row['intent']]
    return rows
