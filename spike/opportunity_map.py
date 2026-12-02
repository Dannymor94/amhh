"""Aggregate skill demand/supply only. No person, unit, or listing identifiers."""
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from .models import Skill
from .domains import DOMAINS
from .services import lock_members

MIN_CELL=5

@transaction.atomic
def skill_map(actor):
    lock_members(actor)
    now=timezone.now()
    # Two distinct counts; join multiplication must not inflate either.
    demand=Q(listing__owner__active=True,listing__status='active',listing__expires_at__gt=now,listing__kind__in=DOMAINS)
    supply=Q(profile__member__active=True,profile__discoverable=True,profile__open_until__gt=now)
    # Independent aggregates avoid a cross product of the two many-to-many relations.
    demands={r['id']:r['n'] for r in Skill.objects.annotate(n=Count('listing',filter=demand,distinct=True)).filter(n__gte=MIN_CELL).values('id','n')}
    supplies={r['id']:r['n'] for r in Skill.objects.annotate(n=Count('profile',filter=supply,distinct=True)).filter(n__gte=MIN_CELL).values('id','n')}
    rows=[]
    for item in Skill.objects.filter(pk__in=set(demands)|set(supplies)).order_by('name').values('id','name')[:100]:
        rows.append({'name':item['name'],'demand':demands.get(item['id']),'supply':supplies.get(item['id'])})
    return rows
