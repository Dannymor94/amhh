"""Explicit transfer of an open assigned ticket to an available independent operator."""
from django.db import connection,transaction
from django.db.models import Exists,OuterRef,Count
from django.utils import timezone
from .models import SupportTicket,TicketHandoff,TicketAppeal,Member
from .services import lock_members,Rejected
from .community import text_value
from .rules import rules
from .notifications import notify
from .admin_actions import append

class RetryTransfer(Rejected): pass

HANDOFF_LIMIT=100

def capped_handoffs():
    # Correlated EXISTS with OFFSET; no join/grouping on the locked ticket query.
    return Exists(TicketHandoff.objects.filter(ticket_id=OuterRef('pk')).order_by()[HANDOFF_LIMIT-1:HANDOFF_LIMIT])

def conflicts(ticket):
    result={ticket.author_id,ticket.conflict_member_id}
    if ticket.category=='content_appeal':
        from .models import ContentAppeal
        row=ContentAppeal.objects.filter(ticket=ticket).values('source__ticket__author_id','source__ticket__assignee_id').first()
        if row is None: raise Rejected('invalid content appeal')
        result.update(row.values())
    if ticket.category=='appeal':
        source=TicketAppeal.objects.filter(ticket=ticket).values('source__author_id','source__assignee_id','source__conflict_member_id').first()
        if source is None: raise Rejected('invalid appeal')
        result.update(source.values())
    return result

@transaction.atomic
def transfer(actor,pk,target,expected_revision,reason):
    if type(target) is not int or actor==target or type(expected_revision) is not int: raise Rejected('invalid transfer')
    reason=text_value(reason,1000)
    # Same serialization boundary as the automatic router.
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[7412201])
        if not cur.fetchone()[0]: raise RetryTransfer('routing busy; retry')
    members=lock_members(actor,target)
    a,t=members[actor],members[target]
    if a.role!='central_admin' or t.role!='central_admin' or t.support_release or not t.support_until or t.support_until<=timezone.now(): raise RetryTransfer('not available')
    ticket=SupportTicket.objects.select_for_update().filter(pk=pk,assignee_id=actor,status='open').first()
    if ticket is None or target in conflicts(ticket): raise Rejected('not eligible')
    latest=TicketHandoff.objects.filter(ticket=ticket).order_by('-pk').values_list('pk',flat=True).first() or 0
    if latest!=expected_revision: raise RetryTransfer('stale transfer')
    if SupportTicket.objects.filter(assignee_id=target,status='open').count()>=rules().ticket_capacity: raise RetryTransfer('capacity reached')
    if TicketHandoff.objects.filter(ticket=ticket).count()>=HANDOFF_LIMIT: raise RetryTransfer('transfer history limit')
    item=TicketHandoff.objects.create(ticket=ticket,source_id=actor,target_id=target,reason=reason)
    ticket.assignee_id=target
    ticket.save(update_fields=['assignee'])
    append(actor,'ticket_handoff',item.pk)
    notify(target,'ticket_assigned',ticket.pk,f'ticket:handoff:{item.pk}')
    return item

@transaction.atomic
def options(actor,pk):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    ticket=SupportTicket.objects.filter(pk=pk,assignee_id=actor,status='open').first()
    if ticket is None: raise Rejected('not assigned')
    blocked=conflicts(ticket)|{actor}
    full=SupportTicket.objects.filter(assignee_id=OuterRef('pk'),status='open').order_by().values('assignee_id').annotate(n=Count('pk')).filter(n__gte=rules().ticket_capacity)
    available=Member.objects.filter(active=True,role='central_admin',support_release=False,support_until__gt=timezone.now()).exclude(pk__in=[i for i in blocked if i is not None]).filter(~Exists(full)).order_by('pk').values_list('pk',flat=True)[:100]
    return {'ticket_id':pk,'capped':TicketHandoff.objects.filter(ticket=ticket).count()>=HANDOFF_LIMIT,'available':list(available),'revision':TicketHandoff.objects.filter(ticket=ticket).order_by('-pk').values_list('pk',flat=True).first() or 0}
