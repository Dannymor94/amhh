"""Human moderation of an active agreement. No forced completion or monetary decision."""
from django.db import transaction
from django.utils import timezone
from .models import Agreement,AgreementDispute,SupportTicket,Member
from .services import Rejected,participant_ids
from .conversations import scope,parties
from .notifications import notify

def clean_reason(value):
    if not isinstance(value,str) or not value.strip() or len(value)>2000: raise Rejected('invalid reason')
    return value.strip()

@transaction.atomic
def open_dispute(actor,pk,revision,reason):
    # A remaining active party may ask for human review even after the
    # other party loses access. Preserve canonical lock order.
    participants=participant_ids(pk)
    if actor not in participants: raise Rejected('not authorized')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=participants).order_by('pk')}
    if set(members)!=participants or not members[actor].active: raise Rejected('not authorized')
    row=Agreement.objects.select_for_update().get(pk=pk)
    reason=clean_reason(reason)
    inactive=not all(m.active for m in members.values())
    if parties(row)!=participants or row.revision!=revision or (row.status!='active' and not (inactive and row.status=='amending')): raise Rejected('not disputable')
    if row.status=='amending':
        from .models import TermsRevision
        if TermsRevision.objects.filter(agreement=row,revision=row.revision,status='pending').update(status='declined')!=1:
            raise Rejected('missing amendment')
    from .models import CancellationProposal
    CancellationProposal.objects.filter(agreement=row,status='pending').update(status='superseded',decided_at=timezone.now())
    other=next(iter(parties(row)-{actor}))
    # No ordinary ticket cap can suppress the first dispute on an active agreement.
    ticket=SupportTicket.objects.create(author_id=actor,conflict_member_id=other,category='dispute',body=reason)
    row.revision+=1
    row.status='disputed'
    row.save(update_fields=['revision','status'])
    dispute=AgreementDispute.objects.create(agreement=row,ticket=ticket,revision=row.revision)
    for member in sorted(parties(row)):
        if members[member].active: notify(member,'dispute_open',row.pk,f'dispute:{dispute.pk}:open')
    return dispute

@transaction.atomic
def resolve(actor,ticket_id,decision,reason):
    if decision not in {'resume','cancel'}: raise Rejected('invalid decision')
    reason=clean_reason(reason)
    seed=AgreementDispute.objects.filter(ticket_id=ticket_id,ticket__assignee_id=actor,status='open').values('agreement_id').first()
    if seed is None: raise Rejected('not authorized')
    agreement_id=seed['agreement_id']
    participants=participant_ids(agreement_id)
    if actor in participants: raise Rejected('conflict of interest')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=participants|{actor}).order_by('pk')}
    if actor not in members or not members[actor].active or members[actor].role!='central_admin': raise Rejected('not authorized')
    row=Agreement.objects.select_for_update().get(pk=agreement_id)
    ticket=SupportTicket.objects.select_for_update().filter(pk=ticket_id,assignee_id=actor,status='open',category='dispute').first()
    dispute=AgreementDispute.objects.select_for_update().filter(ticket_id=ticket_id,agreement=row,status='open').first()
    if ticket is None or dispute is None or parties(row)!=participants or row.status!='disputed' or row.revision!=dispute.revision:
        raise Rejected('stale dispute')
    if decision=='resume' and not all(members.get(i) and members[i].active for i in participants):
        raise Rejected('inactive participant')
    row.status='active' if decision=='resume' else 'cancelled'
    row.revision+=1
    row.save(update_fields=['status','revision'])
    dispute.status='resolved'
    dispute.resolution=decision
    dispute.reason=reason
    dispute.resolver_id=actor
    dispute.resolved_at=timezone.now()
    dispute.save(update_fields=['status','resolution','reason','resolver','resolved_at'])
    ticket.status='closed'
    ticket.save(update_fields=['status'])
    for member in sorted(participants):
        if members[member].active:
            notify(member,'dispute_resolved',row.pk,f'dispute:{dispute.pk}:resolved')
    from .admin_actions import append
    append(actor,'dispute_resume' if decision=='resume' else 'dispute_cancel',dispute.pk)
    return row
