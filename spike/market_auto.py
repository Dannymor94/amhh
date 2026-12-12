"""Private, bounded, deterministic market discovery and reminders. No external effects."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Exists,OuterRef,Count,Q
from django.utils import timezone
from .models import Listing,Skill,Profile,MarketSubscription,RecurringNeed,Notification
from .services import lock_members,Rejected
from .market_contract import INTENTS,FORMATS,LABELS,contract
from .search import available_listings,matches_for_listing
from .notifications import notify

MAX_WATCHES=20
SCAN_BATCH=10
MATCH_BATCH=10
MATCH_WINDOW=timedelta(minutes=10)
MATCH_MEMBER_LIMIT=10

def clean_skill(value):
    if not isinstance(value,str): raise Rejected('invalid skill')
    name=' '.join(value.casefold().split())
    if not name or len(name)>120: raise Rejected('invalid skill')
    return name

@transaction.atomic
def subscribe(actor,intent,skill,fmt='unspecified'):
    lock_members(actor)
    if intent not in INTENTS or fmt not in FORMATS[INTENTS[intent][0]]:
        raise Rejected('invalid subscription')
    name=clean_skill(skill)
    existing=MarketSubscription.objects.filter(member_id=actor,intent=intent,format=fmt,skill__name=name).first()
    if existing: return existing
    if MarketSubscription.objects.filter(member_id=actor).count()>=MAX_WATCHES:
        raise Rejected('subscription limit')
    item,_=Skill.objects.get_or_create(name=name)
    return MarketSubscription.objects.create(member_id=actor,intent=intent,format=fmt,skill=item)

@transaction.atomic
def unsubscribe(actor,pk):
    lock_members(actor)
    row=MarketSubscription.objects.filter(member_id=actor,pk=pk).first()
    if row is None: raise Rejected('not found')
    row.delete()

def watch_candidates(watch,now):
    rows=available_listings(now=now).filter(intent=watch.intent,skills=watch.skill_id).exclude(owner_id=watch.member_id)
    if watch.format!='unspecified':
        rows=rows.filter(format=watch.format)
    return rows

@transaction.atomic
def personal_feed(actor,now=None):
    lock_members(actor)
    now=now or timezone.now()
    # Only the requesting member's own active publications, watches and explicitly
    # opted-in profile are used. A hidden profile is never shown to another member.
    hits={}
    def add(row,reason):
        pk=row['id']
        if pk not in hits: hits[pk]={'id':pk,'title':row['title'],'intent_label':LABELS[row['intent']],'kind':INTENTS[row['intent']][0],'reasons':[]}
        if reason not in hits[pk]['reasons']: hits[pk]['reasons'].append(reason)
    for seed in available_listings(now=now).filter(owner_id=actor).order_by('-pk')[:20]:
        for row in matches_for_listing(seed.pk,actor,now=now):
            add(row,'По вашему объявлению · совпадений по навыкам: '+str(row['overlap']))
    watches=list(MarketSubscription.objects.filter(member_id=actor).select_related('skill').order_by('pk')[:MAX_WATCHES])
    for watch in watches:
        for row in watch_candidates(watch,now).order_by('-pk').values('id','title','intent')[:10]:
            add(row,'По вашему интересу: '+watch.skill.name)
    profile=Profile.objects.filter(member_id=actor,recommendations_opt_in=True).first()
    if profile:
        skill_ids=list(profile.skills.values_list('pk',flat=True)[:20])
        for row in available_listings(now=now).exclude(owner_id=actor).annotate(
            overlap=Count('skills',filter=Q(skills__in=skill_ids),distinct=True)
        ).filter(overlap__gt=0).order_by('-overlap','-pk').values('id','title','intent','overlap')[:20]:
            add(row,'По навыкам вашего профиля')
    return {'matches':list(hits.values())[:30],'watches':[{'id':w.pk,'intent_label':LABELS[w.intent],'skill':w.skill.name,'format':w.format} for w in watches],
            'profile_opt_in':bool(profile)}

@transaction.atomic
def scan_one(pk,actor,now):
    lock_members(actor)
    watch=MarketSubscription.objects.select_for_update(skip_locked=True).filter(pk=pk,member_id=actor,next_scan_at__lte=now).first()
    if watch is None: return 0
    # Member lock serializes all this member's subscriptions, including other workers.
    # A rolling window bounds new match notifications without dropping unseen matches.
    recent=Notification.objects.filter(member_id=actor,kind='market_match',created_at__gt=now-MATCH_WINDOW)
    timestamps=list(recent.order_by('-created_at').values_list('created_at',flat=True)[:MATCH_MEMBER_LIMIT])
    remaining=MATCH_MEMBER_LIMIT-len(timestamps)
    if not remaining:
        watch.next_scan_at=max(now+timedelta(seconds=1),timestamps[-1]+MATCH_WINDOW)
        watch.save(update_fields=['next_scan_at'])
        return 0
    notified=Notification.objects.filter(member_id=actor,kind='market_match',object_id=OuterRef('pk'))
    rows=list(watch_candidates(watch,now).annotate(already=Exists(notified)).filter(already=False).order_by('pk').values_list('pk',flat=True)[:min(MATCH_BATCH,remaining)])
    # Generic notifications contain no title/profile; the linked detail is reauthorized.
    for listing in rows:
        notify(actor,'market_match',listing,f'market:listing:{listing}')
    watch.next_scan_at=now+timedelta(minutes=1 if len(rows)==min(MATCH_BATCH,remaining) else 10)
    watch.save(update_fields=['next_scan_at'])
    return len(rows)

def scan_subscriptions(now,limit=SCAN_BATCH):
    count=0
    due=list(MarketSubscription.objects.filter(member__active=True,next_scan_at__lte=now).order_by('next_scan_at','pk').values_list('pk','member_id')[:min(limit,SCAN_BATCH)])
    for pk,actor in due:
        try: count+=scan_one(pk,actor,now)
        except Rejected: continue
    return count

@transaction.atomic
def set_repeat(actor,pk,expected_revision,days):
    lock_members(actor)
    row=Listing.objects.select_for_update().filter(pk=pk,owner_id=actor).exclude(status='draft').filter(moderation_hidden=False).first()
    if row is None or INTENTS[row.intent][1]!='demand' or type(days) is not int or days not in {0,7,30,90}:
        raise Rejected('invalid recurrence')
    item=RecurringNeed.objects.select_for_update().filter(listing=row).first()
    if type(expected_revision) is not int or expected_revision!=(item.revision if item else 0):
        raise Rejected('stale recurrence')
    if item is None:
        item=RecurringNeed(listing=row,revision=0)
    item.revision+=1
    item.interval_days=days
    item.next_due=timezone.now()+timedelta(days=days) if days else None
    item.save()
    return item

@transaction.atomic
def repeat_one(pk,actor,now):
    lock_members(actor)
    # Listing lock precedes recurrence lock, consistent with set_repeat.
    row=Listing.objects.select_for_update(skip_locked=True).filter(pk=pk,owner_id=actor).first()
    if row is None or INTENTS[row.intent][1]!='demand': return False
    item=RecurringNeed.objects.select_for_update().filter(listing=row,interval_days__gt=0,next_due__lte=now).first()
    if item is None: return False
    notify(actor,'market_repeat',row.pk,f'repeat:{row.pk}:{item.revision}:{item.next_due.isoformat()}')
    # Catch up with one reminder, not one notification per missed period.
    item.next_due=now+timedelta(days=item.interval_days)
    item.save(update_fields=['next_due'])
    return True

def remind_repeats(now,limit=10):
    rows=list(RecurringNeed.objects.filter(listing__owner__active=True,interval_days__gt=0,next_due__lte=now)
              .order_by('next_due','pk').values_list('listing_id','listing__owner_id')[:min(limit,10)])
    count=0
    for pk,actor in rows:
        try: count+=repeat_one(pk,actor,now)
        except Rejected: continue
    return count
