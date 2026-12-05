"""Supplementary bilateral progress tracking, not contractual terms."""
from datetime import date,timedelta
from django.db import transaction
from django.utils import timezone
from .models import AgreementMilestone,CancellationProposal
from .conversations import scope,parties
from .services import Rejected
from .notifications import notify

LIMIT=20

def editable(row):
    return row.status=='active' and not CancellationProposal.objects.filter(agreement=row,status='pending').exists()

@transaction.atomic
def propose(actor,pk,agreement_revision,title,responsible,due_date=None):
    row=scope(pk,actor,write=True)
    if type(agreement_revision) is not int or row.revision!=agreement_revision or not editable(row): raise Rejected('agreement unavailable')
    if not isinstance(title,str) or not title.strip() or len(title)>160 or responsible not in {'self','other'}: raise Rejected('invalid milestone')
    today=timezone.localdate()
    if due_date is not None and (type(due_date) is not date or not today<=due_date<=today+timedelta(days=366)): raise Rejected('invalid due date')
    if AgreementMilestone.objects.filter(agreement=row).count()>=LIMIT: raise Rejected('milestone limit')
    other=next(iter(parties(row)-{actor}))
    item=AgreementMilestone.objects.create(agreement=row,proposed_by_id=actor,responsible_id=actor if responsible=='self' else other,title=title.strip(),due_date=due_date)
    notify(other,'milestone_changed',row.pk,f'milestone:{item.pk}:1')
    return item

@transaction.atomic
def transition(actor,pk,item_id,revision,action):
    row=scope(pk,actor,write=True)
    if not editable(row): raise Rejected('agreement unavailable')
    item=AgreementMilestone.objects.select_for_update().filter(pk=item_id,agreement=row).first()
    if not item or type(revision) is not int or item.revision!=revision or {item.responsible_id,item.proposed_by_id}-parties(row): raise Rejected('stale or forbidden')
    if item.status=='proposed':
        if action=='withdraw' and actor==item.proposed_by_id: status='withdrawn'
        elif actor!=item.proposed_by_id and action in {'approve','decline'}: status='planned' if action=='approve' else 'declined'
        else: raise Rejected('not authorized')
    elif item.status=='planned' and action=='submit' and actor==item.responsible_id: status='submitted'
    elif item.status=='submitted' and actor!=item.responsible_id and action in {'confirm','rework'}: status='done' if action=='confirm' else 'planned'
    else: raise Rejected('invalid transition')
    item.status=status
    item.revision+=1
    item.save(update_fields=['status','revision','updated_at'])
    notify(next(iter(parties(row)-{actor})),'milestone_changed',row.pk,f'milestone:{item.pk}:{item.revision}')
    return item
