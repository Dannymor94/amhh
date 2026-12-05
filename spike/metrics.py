"""Coarse weekly observations, not an event log or an anonymous dataset."""
from datetime import UTC,timedelta
from django.db import connection,transaction
from django.db.models import Count,Exists,OuterRef,Q
from .models import MarketWeek,Listing,Application,Agreement,GroupInterest,LearningGroup
from .opportunity_map import band,MIN_CELL,free_listings,DOMAIN_LABELS
from .market_contract import INTENTS
from .services import lock_members,Rejected

LOCK=7412215
WEEKS=26

def monday(now):
    day=now.astimezone(UTC).date()
    return day-timedelta(days=day.weekday())

def cell(qs,owner):
    totals=qs.aggregate(n=Count('pk',distinct=True),owners=Count(owner,distinct=True))
    return band(totals['n']) if totals['owners']>=MIN_CELL else None

@transaction.atomic
def refresh(now):
    week=monday(now)
    if MarketWeek.objects.filter(week__gte=week).exists(): return False
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[LOCK])
        if not cur.fetchone()[0]: return False
    if MarketWeek.objects.filter(week__gte=week).exists(): return False
    available=free_listings(now)
    demand_intents=[k for k,v in INTENTS.items() if v[1]=='demand']
    # Each cell independently requires distinct active listing owners.
    # Do not publish totals, exact counts or ratios that expose small cells.
    rows=[]
    for kind,label in DOMAIN_LABELS.items():
        demand=available.filter(kind=kind,intent__in=demand_intents)
        replied=demand.annotate(has_reply=Exists(Application.objects.filter(listing_id=OuterRef('pk'))))
        agreements=Agreement.objects.filter(application__listing__kind=kind,application__listing__owner__active=True,application__member__active=True,application__listing__moderation_hidden=False)
        rows.append({'domain':label,'free_demand':cell(demand,'owner_id'),
            'no_reply':cell(replied.filter(has_reply=False),'owner_id'),
            'free_offer':cell(available.filter(kind=kind).exclude(intent__in=demand_intents),'owner_id'),
            'active':cell(agreements.filter(status__in=['active','amending']),'application__listing__owner_id'),
            'completed':cell(agreements.filter(status='completed'),'application__listing__owner_id')})
    groups=LearningGroup.objects.filter(capacity__gt=0,organizer__active=True)
    rows.append({'domain':'Учебные группы','forming':cell(groups.filter(status='forming'),'organizer_id'),
        'started':cell(groups.filter(status='started'),'organizer_id'),
        'attendance':cell(GroupInterest.objects.filter(group__capacity__gt=0,group__organizer__active=True,member__active=True,state='completed'),'member_id')})
    MarketWeek.objects.create(week=week,observed_at=now,rows=rows)
    MarketWeek.objects.filter(week__lt=week-timedelta(weeks=WEEKS-1)).delete()
    return True

@transaction.atomic
def clear_history(now):
    # Offline minimization calls this under table locks; do not rebuild this week.
    with connection.cursor() as cur: cur.execute('SELECT pg_advisory_xact_lock(%s)',[LOCK])
    MarketWeek.objects.all().delete()
    MarketWeek.objects.create(week=monday(now),observed_at=now,rows=[],suppressed=True)

@transaction.atomic
def dashboard(actor):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    return list(MarketWeek.objects.order_by('-week')[:WEEKS])
