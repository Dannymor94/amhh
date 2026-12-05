"""Mutual cancellation; no automatic settlement or slot release."""
from django.db import transaction
from django.utils import timezone
from .models import CancellationProposal
from .conversations import scope,parties
from .services import Rejected
from .notifications import notify

def pending(row):
    return CancellationProposal.objects.filter(agreement=row,status='pending').first()

@transaction.atomic
def propose(actor,pk,revision,reason):
    row=scope(pk,actor,write=True)
    if type(revision) is not int or row.revision!=revision or row.status!='active' or pending(row):
        raise Rejected('stale or invalid cancellation')
    if not isinstance(reason,str) or not reason.strip() or len(reason)>2000: raise Rejected('invalid reason')
    if CancellationProposal.objects.filter(agreement=row,proposed_by_id=actor,created_at__date=timezone.now().date()).count()>=5:
        raise Rejected('daily cancellation proposal limit')
    row.revision+=1
    row.save(update_fields=['revision'])
    item=CancellationProposal.objects.create(agreement=row,proposed_by_id=actor,revision=row.revision,reason=reason.strip())
    notify(next(iter(parties(row)-{actor})),'cancellation_proposed',row.pk,f'cancellation:{item.pk}:new')
    return item

@transaction.atomic
def decide(actor,pk,revision,action):
    row=scope(pk,actor,write=True)
    item=pending(row)
    if type(revision) is not int or row.status!='active' or row.revision!=revision or item is None or item.revision!=revision:
        raise Rejected('stale cancellation')
    if action=='withdraw' and item.proposed_by_id==actor: status='withdrawn'
    elif action in {'accept','decline'} and item.proposed_by_id!=actor: status='accepted' if action=='accept' else 'declined'
    else: raise Rejected('not authorized')
    item.status=status
    item.decided_at=timezone.now()
    item.save(update_fields=['status','decided_at'])
    row.revision+=1
    if status=='accepted': row.status='cancelled'
    row.save(update_fields=['revision','status'])
    notify(next(iter(parties(row)-{actor})),'cancellation_decided',row.pk,f'cancellation:{item.pk}:{status}')
    return row
