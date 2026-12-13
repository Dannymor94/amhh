"""Managed groups; voluntary enrollment with bounded FIFO and bilateral attendance."""
from datetime import date,timedelta
from django.db import transaction
from django.utils import timezone
from django.db.models import Q,Count
from .models import LearningGroup,GroupInterest,Member
from .services import Rejected,lock_members
from .community import text_value
from .rules import rules
from .notifications import notify

class RetryGroup(Rejected): pass

MAX_RECORDS=200
STATES={'enrolled','attendance_offered','completed','attendance_declined'}

@transaction.atomic
def create(actor,title,description,capacity,start_on,end_on,schedule,topic=''):
    lock_members(actor)
    today=timezone.localdate()
    minimum=max(2,rules().group_min)
    if type(capacity) is not int or not minimum<=capacity<=100: raise Rejected('invalid capacity')
    if type(start_on) is not date or type(end_on) is not date or not today<=start_on<=end_on<=today+timedelta(days=366): raise Rejected('invalid dates')
    if not isinstance(topic,str) or len(topic)>120: raise Rejected('invalid topic')
    if LearningGroup.objects.filter(organizer_id=actor,status__in=['forming','started']).count()>=10: raise Rejected('group limit')
    return LearningGroup.objects.create(organizer_id=actor,title=text_value(title,120),description=text_value(description,2000),capacity=capacity,minimum=minimum,start_on=start_on,end_on=end_on,schedule=text_value(schedule,240),topic=' '.join(topic.split()))

def locked(actor,pk,*,maintenance=False):
    # All managed mutations use one canonical member-lock order, then group.
    owner=LearningGroup.objects.filter(pk=pk,capacity__gt=0).values_list('organizer_id',flat=True).first()
    if owner is None: raise Rejected('not found')
    ids=set(GroupInterest.objects.filter(group_id=pk).values_list('member_id',flat=True)[:MAX_RECORDS+1])
    if len(ids)>MAX_RECORDS: raise Rejected('group size limit')
    expected=ids|{actor,owner}
    members={m.pk:m for m in Member.objects.select_for_update(skip_locked=maintenance).filter(pk__in=expected).order_by('pk')}
    if set(members)!=expected or (not maintenance and not members[actor].active): raise Rejected('not authorized')
    group=LearningGroup.objects.select_for_update(skip_locked=maintenance).filter(pk=pk,capacity__gt=0,organizer_id=owner).first()
    if not group or ids!=set(GroupInterest.objects.filter(group_id=pk).values_list('member_id',flat=True)[:MAX_RECORDS+1]): raise RetryGroup('group changed; retry')
    return group,members

def bump(group):
    group.revision+=1
    group.save(update_fields=['revision','status','closure_reason'])

def promote(group,members):
    if group.status!='forming' or timezone.localdate()>group.start_on or not members[group.organizer_id].active: return
    occupied=GroupInterest.objects.filter(group=group,state__in=STATES).count()
    for item in GroupInterest.objects.filter(group=group,state='waitlisted',member_id__in=[m.pk for m in members.values() if m.active]).order_by('queued_at','pk')[:max(0,group.capacity-occupied)]:
        item.state='enrolled';item.save(update_fields=['state'])
        notify(item.member_id,'group_promoted',group.pk,f'group:{group.pk}:promoted:{item.pk}:{group.revision+1}')

@transaction.atomic
def change(actor,pk,revision,action,participant=None):
    group,members=locked(actor,pk)
    if type(revision) is not int or revision!=group.revision: raise RetryGroup('stale group')
    owner=group.organizer_id
    own=actor==owner
    today=timezone.localdate()
    item=GroupInterest.objects.filter(group=group,member_id=actor).first()
    if action=='join':
        if own or not members[owner].active or group.status!='forming' or today>group.start_on: raise Rejected('not open')
        if item and item.state in {'enrolled','waitlisted'}: return group
        if not item and GroupInterest.objects.filter(group=group).count()>=MAX_RECORDS: raise Rejected('group size limit')
        if GroupInterest.objects.filter(member_id=actor,group__capacity__gt=0,group__status__in=['forming','started'],state__in=['enrolled','waitlisted','attendance_offered']).count()>=30: raise Rejected('participation limit')
        # Existing waiting members get priority over a newly joining participant.
        promote(group,members)
        state='enrolled' if GroupInterest.objects.filter(group=group,state__in=STATES).count()<group.capacity else 'waitlisted'
        if item:
            if item.state!='withdrawn': raise Rejected('invalid state')
            item.state=state;item.queued_at=timezone.now();item.save(update_fields=['state','queued_at'])
        else: GroupInterest.objects.create(group=group,member_id=actor,state=state,queued_at=timezone.now())
    elif action=='leave':
        if own or group.status not in {'forming','started'} or not item or item.state not in {'enrolled','waitlisted'}: raise Rejected('not enrolled')
        item.state='withdrawn';item.save(update_fields=['state'])
        promote(group,members)
    elif action=='release_inactive':
        if not own or group.status!='forming' or participant not in members or members[participant].active: raise Rejected('not eligible')
        target=GroupInterest.objects.filter(group=group,member_id=participant,state__in=['enrolled','waitlisted']).first()
        if not target: raise Rejected('not enrolled')
        target.state='withdrawn';target.save(update_fields=['state'])
        promote(group,members)
    elif action=='start':
        count=GroupInterest.objects.filter(group=group,state='enrolled',member__active=True).count()
        if not own or group.status!='forming' or not group.start_on<=today<=group.end_on or count<group.minimum: raise Rejected('not ready')
        group.status='started'
        for entry in GroupInterest.objects.filter(group=group,state__in=['enrolled','waitlisted'],member__active=True):
            notify(entry.member_id,'group_started',group.pk,f'group:{group.pk}:started:{entry.pk}')
    elif action=='finish':
        if not own or group.status!='started' or today<group.end_on: raise Rejected('not ready')
        group.status='completed'
    elif action=='cancel':
        if not own or group.status!='forming': raise Rejected('not cancellable')
        group.status='cancelled'
        group.closure_reason='organizer_cancelled'
        for entry in GroupInterest.objects.filter(group=group,state__in=['enrolled','waitlisted'],member__active=True):
            notify(entry.member_id,'group_cancelled',group.pk,f'group:{group.pk}:cancelled:{entry.pk}')
    elif action=='offer_attendance':
        if not own or group.status not in {'started','completed'} or today<group.end_on or participant not in members or not members[participant].active: raise Rejected('not eligible')
        target=GroupInterest.objects.filter(group=group,member_id=participant,state='enrolled').first()
        if not target: raise Rejected('not enrolled')
        target.state='attendance_offered';target.save(update_fields=['state'])
        notify(participant,'group_attendance',group.pk,f'group:{group.pk}:attendance:{target.pk}')
    elif action in {'confirm_attendance','decline_attendance'}:
        if own or group.status not in {'started','completed','interrupted'} or not item or item.state!='attendance_offered': raise Rejected('not eligible')
        item.state='completed' if action=='confirm_attendance' else 'attendance_declined'
        item.save(update_fields=['state'])
        if members[owner].active: notify(owner,'group_attendance',group.pk,f'group:{group.pk}:result:{item.pk}')
    else: raise Rejected('invalid action')
    bump(group)
    return group

@transaction.atomic
def detail(actor,pk):
    lock_members(actor)
    group=LearningGroup.objects.filter(pk=pk,capacity__gt=0).first()
    if not group: raise Rejected('not found')
    own=group.organizer_id==actor
    item=GroupInterest.objects.filter(group=group,member_id=actor).first()
    organizer_active=Member.objects.filter(pk=group.organizer_id,active=True).exists()
    if not organizer_active and not item and not own: raise Rejected('not found')
    if group.status in {'cancelled','interrupted'} and not own and not item: raise Rejected('not found')
    rows=GroupInterest.objects.filter(group=group)
    roster=list(rows.order_by('queued_at','pk').values('member_id','member__active','state')[:MAX_RECORDS]) if own else []
    from .avatars import participant_identities
    identities=participant_identities(actor,{row['member_id'] for row in roster})
    for row in roster:
        row['participant_profile']=identities.get(row['member_id'])
    today=timezone.localdate()
    counts=rows.aggregate(count=Count('pk',filter=Q(state__in=STATES,member__active=True)),
        occupied=Count('pk',filter=Q(state__in=STATES)),
        waiting=Count('pk',filter=Q(state='waitlisted',member__active=True)),
        enrolled=Count('pk',filter=Q(state='enrolled',member__active=True)))
    return {'group':group,'own':own,'item':item,'organizer_active':organizer_active,'today':today,
        'minimum':group.minimum,**counts,'needed':max(0,group.minimum-counts['enrolled']),
        'can_start':own and organizer_active and group.status=='forming'
            and group.start_on<=today<=group.end_on and counts['enrolled']>=group.minimum,
        'roster':roster}


@transaction.atomic
def catalog(actor,mode='open',q='',page=1):
    from .paging import page_rows
    lock_members(actor)
    if mode not in {'open','mine'} or not isinstance(q,str) or len(q)>120: raise Rejected('invalid filter')
    qs=LearningGroup.objects.filter(capacity__gt=0)
    if mode=='mine':
        qs=qs.filter(Q(organizer_id=actor)|Q(groupinterest__member_id=actor)).distinct()
    else:
        qs=qs.filter(organizer__active=True,status='forming',start_on__gte=timezone.localdate())
    if q.strip(): qs=qs.filter(Q(topic__icontains=q.strip())|Q(title__icontains=q.strip()))
    # Count with a separate bounded query to avoid join fan-out on "mine".
    rows,pager=page_rows(qs.order_by('-pk'),30,page)
    ids=[g.pk for g in rows]
    counts={r['group_id']:r['n'] for r in GroupInterest.objects.filter(group_id__in=ids,state__in=STATES).values('group_id').annotate(n=Count('pk'))}
    states=dict(GroupInterest.objects.filter(group_id__in=ids,member_id=actor).values_list('group_id','state'))
    for g in rows:
        g.occupied=counts.get(g.pk,0)
        g.my_state=states.get(g.pk,'')
        g.own=g.organizer_id==actor
    return {'groups':rows,'pager':pager,'mode':mode,'q':q.strip()}


# Seven days for a delayed human finish; never manufacture a completion.
FINISH_GRACE_DAYS=7

def closure_due(today):
    return LearningGroup.objects.filter(capacity__gt=0,status__in=['forming','started']).filter(
        Q(organizer__active=False)|Q(status='forming',end_on__lt=today)|Q(status='started',end_on__lt=today-timedelta(days=FINISH_GRACE_DAYS)))

@transaction.atomic
def close_abandoned(pk,owner,today):
    group,members=locked(owner,pk,maintenance=True)
    if group.organizer_id!=owner or group.status not in {'forming','started'}: return False
    if not members[owner].active: reason='organizer_unavailable'
    elif group.status=='forming' and group.end_on<today: reason='missed_start'
    elif group.status=='started' and group.end_on<today-timedelta(days=FINISH_GRACE_DAYS): reason='missing_finish'
    else: return False
    group.status='cancelled' if group.status=='forming' else 'interrupted'
    group.closure_reason=reason
    bump(group)
    recipients=set(GroupInterest.objects.filter(group=group,member__active=True,state__in=['enrolled','waitlisted','attendance_offered']).values_list('member_id',flat=True))
    if members[owner].active: recipients.add(owner)
    for member_id in sorted(recipients):
        notify(member_id,'group_auto_closed',group.pk,f'group:{group.pk}:auto-closed')
    return True

def close_due(now,limit=50):
    today=timezone.localdate(now)
    count=0
    for pk,owner in list(closure_due(today).order_by('pk').values_list('pk','organizer_id')[:limit]):
        try: count+=close_abandoned(pk,owner,today)
        except Rejected: continue
    return count
