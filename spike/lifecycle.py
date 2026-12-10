"""Owner-controlled listing lifecycle; never mutate existing agreements."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import Listing,Application
from .services import lock_members,Rejected,require_publication_room
from .rules import rules
from django.db.models import F,Q

@transaction.atomic
def transition(actor,pk,expected_revision,action):
    lock_members(actor)
    row=Listing.objects.select_for_update().filter(pk=pk,owner_id=actor,revision=expected_revision).first()
    if row is None: raise Rejected('stale or forbidden')
    now=timezone.now()
    if action=='archive' and row.status in {'active','draft'}:
        row.status='archived'
    elif ((action=='renew' and row.status in {'active','archived'}) or (action=='publish' and row.status=='draft')) and not row.moderation_hidden:
        from .account import require_city
        require_city(row.format,row.region)
        if Application.objects.filter(listing=row,accepted=True).count()>=row.capacity:
            raise Rejected('capacity exhausted')
        require_publication_room(actor,now,exclude_listing=row.pk)
        row.status='active'
        row.expires_at=now+timedelta(days=rules().listing_days)
    else:
        raise Rejected('invalid transition')
    row.revision+=1
    row.save(update_fields=['status','expires_at','revision'])
    if action=='archive':
        from .opportunity_map import suppress_snapshot
        suppress_snapshot(markets=True)
    return row

def due(now,days):
    return Listing.objects.filter(owner__active=True,moderation_hidden=False,status='active',expires_at__gt=now,
        expires_at__lte=now+timedelta(days=days)).filter(
        Q(reminded_revision__isnull=True)|~Q(reminded_revision=F('revision')))

@transaction.atomic
def remind_one(pk,owner,now,days):
    lock_members(owner)
    row=due(now,days).select_for_update(of=('self',),skip_locked=True).filter(pk=pk,owner_id=owner).first()
    if row is None: return False
    if Application.objects.filter(listing=row,accepted=True).count()<row.capacity:
        from .notifications import notify
        notify(owner,'listing_due',row.pk,f'listing:{row.pk}:due:{row.revision}')
    # Filled listings do not need a renewal reminder; don't block the bounded queue.
    row.reminded_revision=row.revision
    row.save(update_fields=['reminded_revision'])
    return True

def remind_due(now,limit=50):
    days=rules().reminder_days
    rows=list(due(now,days).order_by('expires_at','pk').values_list('pk','owner_id')[:limit])
    count=0
    for pk,owner in rows:
        try: count+=remind_one(pk,owner,now,days)
        except Rejected: continue
    return count
