"""Coarse daily market snapshot, not an anonymous dataset or real-time count."""
from datetime import UTC,timedelta
from django.utils import timezone
from django.db import connection,transaction
from django.db.models import Count,Sum,Q,F,Value,OuterRef,Subquery,IntegerField,Case,When,CharField
from django.db.models.functions import Coalesce
from .models import Listing,Application,Profile,MarketSnapshot
from .market_contract import INTENTS
from .services import lock_members
from .rules import rules

MIN_CELL=5
MAX_ROWS=100
SNAPSHOT_LOCK=7412203
DOMAIN_LABELS={'work':'Работа','freelance':'Фриланс','learning':'Обучение'}
FORMAT_LABELS={'all':'','unspecified':'Формат не указан','course':'Курсы','mentoring':'Наставничество'}

def band(n):
    if n<MIN_CELL:return None
    if n<10:return '5–9'
    if n<20:return '10–19'
    if n<50:return '20–49'
    return '50+'

def band_floor(n):
    return 50 if n>=50 else 20 if n>=20 else 10 if n>=10 else 5 if n>=5 else 0

def free_listings(now):
    taken=Application.objects.filter(listing_id=OuterRef('pk'),accepted=True).order_by().values('listing_id').annotate(n=Count('pk')).values('n')
    return Listing.objects.filter(owner__active=True,moderation_hidden=False,status='active',expires_at__gt=now,intent__in=INTENTS).annotate(
        free=F('capacity')-Coalesce(Subquery(taken,output_field=IntegerField()),Value(0))
    ).filter(free__gt=0)

@transaction.atomic
def refresh_market_snapshot(now):
    day=now.astimezone(UTC).date()
    # Fast path on every tick; serialize only the daily calculation.
    if MarketSnapshot.objects.filter(pk=1,as_of__gte=day).exists():return False
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[SNAPSHOT_LOCK])
        if not cur.fetchone()[0]:return False
    if MarketSnapshot.objects.filter(pk=1,as_of__gte=day).exists():return False
    groups=free_listings(now).filter(skills__isnull=False).annotate(
        bucket=Case(When(kind='learning',then=F('format')),default=Value('all'),output_field=CharField())
    ).values('kind','bucket','skills__name','intent').annotate(
        owners=Count('owner_id',distinct=True),publications=Count('pk',distinct=True),slots=Sum('free')
    ).filter(owners__gte=MIN_CELL).order_by('kind','skills__name','bucket','intent')[:MAX_ROWS*4]
    cells={}
    threshold=max(MIN_CELL,rules().group_min)
    for cell in groups:
        key=(cell['kind'],cell['skills__name'],cell['bucket'])
        row=cells.setdefault(key,{'domain':DOMAIN_LABELS[key[0]],'name':key[1],
            'format':FORMAT_LABELS.get(key[2],FORMAT_LABELS['unspecified']),
            'demand':None,'offer':None,'group_candidate':False})
        side=INTENTS[cell['intent']][1]
        row[side]={'participants':band(cell['owners']),'publications':band(cell['publications']),'slots':band(cell['slots'])}
        if key[0]=='learning' and key[2]=='course' and side=='demand' and band_floor(cell['owners'])>=threshold:
            row['group_candidate']=True
    profiles=Profile.objects.filter(member__active=True,discoverable=True,moderation_hidden=False,open_until__gt=now,skills__isnull=False).values('skills__name').annotate(
        owners=Count('member_id',distinct=True)
    ).filter(owners__gte=MIN_CELL).order_by('skills__name')[:MAX_ROWS]
    MarketSnapshot.objects.update_or_create(pk=1,defaults={'as_of':day,'markets':list(cells.values())[:MAX_ROWS],
        'profiles':[{'name':r['skills__name'],'participants':band(r['owners'])} for r in profiles],
        'markets_suppressed':False,'profiles_suppressed':False})
    return True

@transaction.atomic
def suppress_snapshot(*,markets=False,profiles=False):
    """Clear entire affected sections, not one cell; do not re-publish intraday.
    Same transaction as the privacy change. Serialize with daily refresh.
    """
    if not (markets or profiles): return
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(%s)',[SNAPSHOT_LOCK])
    updates={}
    if markets: updates.update(markets=[],markets_suppressed=True)
    if profiles: updates.update(profiles=[],profiles_suppressed=True)
    MarketSnapshot.objects.filter(pk=1).update(**updates)

@transaction.atomic
def skill_map(actor):
    lock_members(actor)
    row=MarketSnapshot.objects.filter(pk=1).first()
    if row is None:return {'as_of':None,'rows':[],'profiles':[],'stale':False}
    if row.as_of<timezone.now().astimezone(UTC).date()-timedelta(days=1):
        return {'as_of':row.as_of,'rows':[],'profiles':[],'stale':True}
    return {'as_of':row.as_of,'rows':row.markets if not row.markets_suppressed else [],'profiles':row.profiles if not row.profiles_suppressed else [],'stale':False,
            'markets_suppressed':row.markets_suppressed,'profiles_suppressed':row.profiles_suppressed}
