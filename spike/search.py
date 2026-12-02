"""Bounded opt-in discovery, Russian stemming and a tiny explicit synonym dictionary."""
from django.contrib.postgres.search import SearchQuery, SearchVector
from django.db import transaction
from django.db.models import Q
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
    if len(q)>MAX_QUERY or kind not in {'all','people',*DOMAINS}:
        raise ValueError('invalid search')
    qs = listings()
    if kind in DOMAINS:
        qs = qs.filter(kind=kind)
    profiles = Profile.objects.filter(member__active=True,discoverable=True)
    if q.strip():
        terms=expanded(q)
        query=fts(terms)
        qs=qs.annotate(document=SearchVector('title','description',config='russian')).filter(document=query)
        skill_filter=Q()
        for term in terms:
            skill_filter |= Q(skills__name__iexact=term)
        profiles=profiles.annotate(document=SearchVector('headline','summary',config='russian')).filter(Q(document=query)|skill_filter).distinct()
    return {
        'listings':[] if kind=='people' else list(qs.order_by('-id').values('id','kind','title','description','capacity')[:LIMIT]),
        'profiles':[] if kind in DOMAINS else list(profiles.order_by('-id').values('id','headline','summary')[:LIMIT]),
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
