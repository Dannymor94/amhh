"""Owner-controlled listing lifecycle; never mutate existing agreements."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import Listing,Application
from .services import lock_members,Rejected

@transaction.atomic
def transition(actor,pk,expected_revision,action):
    lock_members(actor)
    row=Listing.objects.select_for_update().filter(pk=pk,owner_id=actor,revision=expected_revision).first()
    if row is None: raise Rejected('stale or forbidden')
    now=timezone.now()
    if action=='archive' and row.status=='active':
        row.status='archived'
    elif action=='renew' and row.status in {'active','archived'}:
        if Application.objects.filter(listing=row,accepted=True).count()>=row.capacity:
            raise Rejected('capacity exhausted')
        row.status='active'
        row.expires_at=now+timedelta(days=30)
    else:
        raise Rejected('invalid transition')
    row.revision+=1
    row.save(update_fields=['status','expires_at','revision'])
    return row
