"""Community self-organization; human approval of development tasks."""
from datetime import timedelta
from django.db import transaction, connection
from django.db.models import Count, Q, F
from django.utils import timezone
from .models import Initiative, InitiativeVote, LearningGroup, GroupInterest, Gratitude, SupportTicket, Member, Listing, Agreement, InitiativeDecision
from .services import lock_members, Rejected,require_publication_room
from .conversations import scope

from .rules import rules

class RateLimited(Rejected): pass
class FeedbackConflict(Rejected): pass
CATEGORIES={'support','technical','complaint','suggestion'}

def text_value(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise Rejected('invalid text')
    return value.strip()

@transaction.atomic
def propose(actor,title,description):
    lock_members(actor)
    if Initiative.objects.filter(author_id=actor,created_at__gt=timezone.now()-timedelta(days=1)).count()>=rules().initiative_daily:
        raise RateLimited('daily initiative limit')
    return Initiative.objects.create(author_id=actor,title=text_value(title,120),description=text_value(description,2000))

@transaction.atomic
def vote(actor,pk):
    lock_members(actor)
    item=Initiative.objects.select_for_update(of=('self',)).filter(pk=pk,status='open',author__active=True).first()
    if not item: raise Rejected('not open')
    return InitiativeVote.objects.get_or_create(initiative=item,member_id=actor)[0]

@transaction.atomic
def publish_task(actor,pk,reason=None):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    item=Initiative.objects.select_for_update(of=('self',)).filter(pk=pk,author__active=True).first()
    if not item: raise Rejected('not found')
    if item.listing_id: return item.listing
    if item.status!='open': raise Rejected('not open')
    reason=text_value(reason,2000)
    votes=InitiativeVote.objects.filter(initiative=item,member__active=True).count()
    # Explicit human decision; votes never execute code or automatically publish tasks.
    now=timezone.now()
    require_publication_room(actor,now)
    listing=Listing.objects.create(owner_id=actor,kind='freelance',title=item.title,
        description=item.description,capacity=1,expires_at=now+timedelta(days=rules().listing_days))
    item.listing=listing
    item.status='published'
    item.save(update_fields=['listing','status'])
    InitiativeDecision.objects.create(initiative=item,reviewer_id=actor,reason=reason,votes_snapshot=votes)
    from .admin_actions import append
    append(actor,'initiative_published',item.pk)
    return listing

@transaction.atomic
def create_group(actor,title,description):
    lock_members(actor)
    return LearningGroup.objects.create(organizer_id=actor,title=text_value(title,120),description=text_value(description,2000))

@transaction.atomic
def interest(actor,pk):
    owner=LearningGroup.objects.filter(pk=pk).values_list('organizer_id',flat=True).first()
    if owner is None or owner==actor: raise Rejected('not eligible')
    lock_members(actor,owner)
    group=LearningGroup.objects.select_for_update(of=('self',)).filter(pk=pk,status='forming',organizer_id=owner,capacity=0).first()
    if not group: raise Rejected('not eligible')
    return GroupInterest.objects.get_or_create(group=group,member_id=actor)[0]

@transaction.atomic
def start_group(actor,pk):
    # Snapshot participant IDs, lock all members in global order, then lock group.
    # A changed interest set rejects this attempt; never acquire member locks after group.
    if not LearningGroup.objects.filter(pk=pk,organizer_id=actor).exists(): raise Rejected('not authorized')
    ids=set(GroupInterest.objects.filter(group_id=pk).values_list('member_id',flat=True))
    locked={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids|{actor}).order_by('pk')}
    if actor not in locked or not locked[actor].active: raise Rejected('not authorized')
    group=LearningGroup.objects.select_for_update(of=('self',)).filter(pk=pk,organizer_id=actor,capacity=0).first()
    if not group: raise Rejected('not authorized')
    if group.status=='started': return group
    if ids!=set(GroupInterest.objects.filter(group_id=pk).values_list('member_id',flat=True)):
        raise Rejected('interest set changed; retry')
    if group.status!='forming' or sum(locked[i].active for i in ids if i in locked)<rules().group_min:
        raise Rejected('not ready')
    group.status='started'
    group.save(update_fields=['status'])
    return group

@transaction.atomic
def thank(actor,pk):
    row=scope(pk,actor,write=True)
    if row.status!='completed': raise Rejected('not completed')
    # Optional private acknowledgement, no payment or change to privileges.
    return Gratitude.objects.get_or_create(agreement=row,member_id=actor)[0]

@transaction.atomic
def community_page(actor):
    member=lock_members(actor)[actor]
    initiatives=list(Initiative.objects.filter(author__active=True).annotate(
        votes=Count('initiativevote',filter=Q(initiativevote__member__active=True),distinct=True)
    ).order_by('-pk').values('id','title','description','status','listing_id','votes','listing__status','decision__reason','decision__votes_snapshot','initiativeacceptance__decision')[:50])
    from .learning import STATES
    groups=list(LearningGroup.objects.filter(organizer__active=True).exclude(status__in=['cancelled','interrupted'],capacity__gt=0).annotate(
        count=Count('groupinterest',filter=Q(groupinterest__member__active=True,groupinterest__state__in=['interested','enrolled','attendance_offered','completed','attendance_declined']),distinct=True),
        occupied=Count('groupinterest',filter=Q(groupinterest__state__in=STATES),distinct=True)
    ).order_by('-pk').values('id','title','description','status','organizer_id','count','occupied','capacity','start_on','end_on','topic')[:50])
    minimum=rules().group_min
    joined=set(GroupInterest.objects.filter(member_id=actor,group_id__in=[g['id'] for g in groups]).values_list('group_id',flat=True))
    voted=set(InitiativeVote.objects.filter(member_id=actor,initiative_id__in=[i['id'] for i in initiatives]).values_list('initiative_id',flat=True))
    linked=[i['listing_id'] for i in initiatives if i['listing_id']]
    # Development task capacity is one; show only aggregate progress, never agreement content.
    outcomes=dict(Agreement.objects.filter(application__listing_id__in=linked).values_list('application__listing_id','status'))
    for i in initiatives:
        i['voted']=i['id'] in voted
        i['task_state']=outcomes.get(i['listing_id'],i['listing__status'] or '')
    for g in groups:
        g['own']=g.pop('organizer_id')==actor
        g['ready']=g['count']>=minimum
        g['joined']=g['id'] in joined
    return {'initiatives':initiatives,'groups':groups,'admin':member.role=='central_admin'}

@transaction.atomic
def report(actor,category,body,nonce=None):
    lock_members(actor)
    if category not in CATEGORIES: raise Rejected('invalid category')
    body=text_value(body,2000)
    if nonce is not None:
        from uuid import UUID
        if not isinstance(nonce,UUID): raise Rejected('invalid submission')
        existing=SupportTicket.objects.filter(author_id=actor,submit_nonce=nonce).first()
        if existing is not None:
            if existing.category!=category or existing.body!=body:
                raise FeedbackConflict('submission conflict')
            return existing
    if SupportTicket.objects.filter(author_id=actor,created_at__gt=timezone.now()-timedelta(days=1)).count()>=rules().ticket_daily:
        raise RateLimited('daily ticket limit')
    return SupportTicket.objects.create(author_id=actor,category=category,body=body,submit_nonce=nonce)

@transaction.atomic
def route_tickets(limit=50):
    # Serialize routing only. No private message payload leaves the database.
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[7412201])
        if not cur.fetchone()[0]: return 0
    now=timezone.now()
    locked=list(Member.objects.select_for_update(skip_locked=True).filter(active=True,role='central_admin').filter(Q(support_until__gt=now)|Q(support_release=True)).order_by('pk'))
    releasing={m.pk for m in locked if m.support_release}
    ids=[m.pk for m in locked if not m.support_release and m.support_until and m.support_until>now]
    if not ids: return 0
    loads={i:0 for i in ids}
    for r in SupportTicket.objects.filter(status='open',assignee_id__in=ids).values('assignee_id').annotate(n=Count('pk')):
        loads[r['assignee_id']]=r['n']
    capacity=rules().ticket_capacity
    eligible=[i for i in ids if loads[i]<capacity]
    if not eligible: return 0
    tickets=SupportTicket.objects.select_for_update(skip_locked=True,of=('self',)).filter(status='open').filter(
        Q(assignee__isnull=True)|Q(assignee__active=False)|~Q(assignee__role='central_admin')|Q(assignee_id__in=releasing)
    )
    # Filter conflicts before slicing even with multiple eligible operators.
    assignable=Q(pk__in=[])
    for i in eligible:
        assignable |= ~Q(author_id=i) & (Q(conflict_member__isnull=True)|~Q(conflict_member_id=i)) & (Q(appeal_case__source__conflict_member__isnull=True)|~Q(appeal_case__source__conflict_member_id=i)) & (Q(appeal_case__source__author__isnull=True)|~Q(appeal_case__source__author_id=i)) & (Q(appeal_case__source__assignee__isnull=True)|~Q(appeal_case__source__assignee_id=i)) & (Q(contentappeal__source__ticket__author__isnull=True)|~Q(contentappeal__source__ticket__author_id=i)) & (Q(contentappeal__source__ticket__assignee__isnull=True)|~Q(contentappeal__source__ticket__assignee_id=i))
    from .ticket_handoff import capped_handoffs,HANDOFF_LIMIT
    tickets=tickets.filter(assignable).filter(~capped_handoffs()).order_by(F('escalated_at').asc(nulls_last=True),'pk')[:limit]
    count=0
    for t in tickets:
        conflicts={t.author_id,t.conflict_member_id}
        if t.category=='content_appeal':
            from .models import ContentAppeal
            case=ContentAppeal.objects.filter(ticket=t).values('source__ticket__author_id','source__ticket__assignee_id').first()
            if case is None: continue
            conflicts.update(case.values())
        if t.category=='appeal':
            from .models import TicketAppeal
            case=TicketAppeal.objects.filter(ticket=t).values('source__conflict_member_id','source__assignee_id').first()
            if case is None: continue
            conflicts.update(case.values())
            conflicts.add(TicketAppeal.objects.filter(ticket=t).values_list('source__author_id',flat=True).first())
        candidates=[i for i in eligible if i not in conflicts and loads[i]<capacity]
        if not candidates: continue
        i=min(candidates,key=lambda k:(loads[k],k))
        if t.assignee_id is not None:
            from .models import TicketHandoff
            from .admin_actions import append
            from .notifications import notify
            if TicketHandoff.objects.filter(ticket=t).count()>=HANDOFF_LIMIT: continue
            opted=t.assignee_id in releasing
            item=TicketHandoff.objects.create(ticket=t,source_id=t.assignee_id,target_id=i,automatic=True,reason='Плановое отсутствие: разрешена передача' if opted else 'Автоматическое распределение: прежний ответственный недоступен по статусу или роли')
            if opted: append(t.assignee_id,'ticket_auto_handoff',item.pk)
            notify(i,'ticket_assigned',t.pk,f'ticket:handoff:{item.pk}')
        t.assignee_id=i
        t.save(update_fields=['assignee'])
        loads[i]+=1
        count+=1
    return count

@transaction.atomic
def tickets_page(actor,page=1,ticket_id=None):
    from .paging import page_rows
    member=lock_members(actor)[actor]
    q=Q(author_id=actor)
    if member.role=='central_admin': q|=Q(assignee_id=actor)
    qs=SupportTicket.objects.filter(q)
    if ticket_id is not None:
        qs=qs.filter(pk=ticket_id)
        if not qs.exists(): raise Rejected('not found')
    qs=qs.order_by('-pk').values('id','category','body','final_reply','replied_at','status','author_id','assignee_id','escalated_at','dispute__resolution','submitted_appeal__id','appeal_case__decision','appeal_case__reason','contentreport__id','contentreport__decision','contentappeal__id','contentappeal__decision','contentappeal__reason')
    rows,pager=page_rows(qs,50,page)
    for r in rows:
        assignee=r.pop('assignee_id')
        own=r.pop('author_id')==actor
        r['assigned_to_me']=assignee==actor and member.role=='central_admin'
        r['can_appeal']=own and r['status']=='closed' and r['category'] not in {'appeal','content_appeal'} and assignee is not None and r['submitted_appeal__id'] is None
    return rows,pager

def tickets_for(actor):
    return tickets_page(actor)[0]

@transaction.atomic
def close_ticket(actor,pk,reply=None):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    text=text_value(reply,2000) if reply is not None else None
    ticket=SupportTicket.objects.select_for_update(of=('self',)).filter(pk=pk,assignee_id=actor,category__in=CATEGORIES).exclude(author_id=actor).first()
    if ticket is None: raise Rejected('not authorized')
    if ticket.status!='open':
        # Identical replay after a committed reply does not create another notice or audit record.
        if ticket.status=='closed' and text is not None and ticket.final_reply==text and ticket.replied_at is not None: return
        raise Rejected('not authorized or closed')
    ticket.status='closed'
    fields=['status']
    if text is not None:
        ticket.final_reply=text
        ticket.replied_at=timezone.now()
        fields+=['final_reply','replied_at']
    ticket.save(update_fields=fields)
    from .admin_actions import append
    append(actor,'ticket_closed',pk)
    if text is not None:
        from .notifications import notify
        notify(ticket.author_id,'ticket_reply',pk,f'ticket:reply:{pk}')

@transaction.atomic
def withdraw_vote(actor,pk):
    lock_members(actor)
    item=Initiative.objects.select_for_update(of=('self',)).filter(pk=pk,status='open').first()
    if not item: raise Rejected('not open')
    InitiativeVote.objects.filter(initiative=item,member_id=actor).delete()

@transaction.atomic
def leave_group(actor,pk):
    lock_members(actor)
    group=LearningGroup.objects.select_for_update(of=('self',)).filter(pk=pk,status__in=['forming','started'],capacity=0).first()
    if not group: raise Rejected('not found')
    GroupInterest.objects.filter(group=group,member_id=actor).delete()
