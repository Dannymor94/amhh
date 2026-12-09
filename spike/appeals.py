"""Independent second-look intake; no automatic reversal of agreement or sanctions."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import SupportTicket,TicketAppeal
from .services import lock_members,Rejected
from .community import text_value
from .paging import page_rows

@transaction.atomic
def submit(actor,pk,reason):
    lock_members(actor)
    source=SupportTicket.objects.select_for_update().filter(pk=pk,author_id=actor,status='closed',assignee__isnull=False).exclude(category__in=['appeal','content_appeal']).first()
    if source is None or TicketAppeal.objects.filter(source=source).exists(): raise Rejected('not appealable')
    ticket=SupportTicket.objects.create(author_id=actor,conflict_member_id=source.assignee_id,category='appeal',body=text_value(reason,2000))
    return TicketAppeal.objects.create(source=source,ticket=ticket)

@transaction.atomic
def resolve(actor,pk,decision,reason):
    if decision not in {'upheld','review_needed'}: raise Rejected('invalid decision')
    reason=text_value(reason,2000)
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    ticket=SupportTicket.objects.select_for_update().filter(pk=pk,assignee_id=actor,status='open',category='appeal').first()
    if ticket is None: raise Rejected('not assigned')
    case=TicketAppeal.objects.select_for_update(of=('self',)).select_related('source').filter(ticket=ticket,decision='').first()
    if case is None or actor in {ticket.author_id,ticket.conflict_member_id,case.source.author_id,case.source.assignee_id,case.source.conflict_member_id}:
        raise Rejected('conflict or stale appeal')
    case.decision=decision
    case.reason=reason
    case.reviewer_id=actor
    case.resolved_at=timezone.now()
    case.save(update_fields=['decision','reason','reviewer','resolved_at'])
    ticket.status='closed'
    ticket.save(update_fields=['status'])
    from .admin_actions import append
    append(actor,'appeal_reviewed',case.pk)
    return case

@transaction.atomic
def escalate_due(now,limit=50):
    if type(limit) is not int or not 1<=limit<=500: raise ValueError('invalid limit')
    ids=list(SupportTicket.objects.select_for_update(skip_locked=True).filter(status='open',escalated_at__isnull=True,created_at__lte=now-timedelta(hours=24)).order_by('created_at','pk').values_list('pk',flat=True)[:limit])
    return SupportTicket.objects.filter(pk__in=ids).update(escalated_at=now)

@transaction.atomic
def escalation_queue(actor,page=1):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    # Read-only visibility of already overdue items must not depend on worker progress.
    cutoff=timezone.now()-timedelta(hours=24)
    rows=SupportTicket.objects.filter(status='open').filter(Q(escalated_at__isnull=False)|Q(created_at__lte=cutoff))
    return page_rows(rows.order_by('created_at','pk').values('id','category','created_at','escalated_at','assignee_id'),50,page)
