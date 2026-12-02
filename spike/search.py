"""Bounded opt-in discovery, Russian stemming and a tiny explicit synonym dictionary."""
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db import transaction
from django.db.models import Q, Case, When, Value, BooleanField
from django.utils import timezone
from .domains import DOMAINS
from .models import Listing, Profile, Application
from .services import lock_members, Rejected

SYNONYM_GROUPS = (
    ('программист','разработчик'),
    ('видеомонтаж','монтаж видео'),
)
MAX_QUERY = 120
LIMIT = 30

def expanded(q):
    normalized = ' '.join(q.casefold().split())
    return next((g for g in SYNONYM_GROUPS if normalized in g), (normalized,))

def fts(terms):
    query = SearchQuery(terms[0],config='russian',search_type='plain')
    for term in terms[1:]:
        query |= SearchQuery(term,config='russian',search_type='plain')
    return query

def listings():
    return Listing.objects.filter(owner__active=True,status='active',expires_at__gt=timezone.now(),kind__in=DOMAINS)

@transaction.atomic
def discover(actor,q='',kind='all'):
    lock_members(actor)
    if len(q)>MAX_QUERY or kind not in {'all','people','open',*DOMAINS}:
        raise ValueError('invalid search')
    qs = listings()
    if kind in DOMAINS:
        qs = qs.filter(kind=kind)
    profiles = Profile.objects.filter(member__active=True,discoverable=True)
    now=timezone.now()
    if kind=='open': profiles=profiles.filter(open_until__gt=now)
    profiles=profiles.annotate(is_open=Case(When(open_until__gt=now,then=Value(True)),default=Value(False),output_field=BooleanField()))
    if q.strip():
        terms=expanded(q)
        query=fts(terms)
        listing_skill=Q()
        for term in terms:
            listing_skill |= Q(skills__name__iexact=term)
        qs=qs.annotate(document=SearchVector('title','description',config='russian')).filter(Q(document=query)|listing_skill).distinct()
        skill_filter=Q()
        for term in terms:
            skill_filter |= Q(skills__name__iexact=term)
        profiles=profiles.annotate(document=SearchVector('headline','summary',config='russian')).filter(Q(document=query)|skill_filter).distinct()
    return {
        'listings':[] if kind in {'people','open'} else list(qs.order_by('-id').values('id','kind','title','description','capacity')[:LIMIT]),
        'profiles':[] if kind in DOMAINS else list(profiles.order_by('-id').values('id','headline','summary','is_open')[:LIMIT]),
    }

@transaction.atomic
def visible_listing(actor,pk):
    lock_members(actor)
    row=listings().filter(pk=pk).values('id','kind','title','description','capacity','owner_id').first()
    if row is None:
        raise Rejected('not found')
    owner=row.pop('owner_id')
    row['own']=owner==actor
    row['applied']=Application.objects.filter(listing_id=pk,member_id=actor).exists()
    return row
