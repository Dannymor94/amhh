"""Community self-organization; human approval of development tasks."""
from datetime import timedelta
from django.db import transaction, connection
from django.db.models import Count, Q
from django.utils import timezone
from .models import Initiative, InitiativeVote, LearningGroup, GroupInterest, Gratitude, SupportTicket, Member, Listing
from .services import lock_members, Rejected
from .conversations import scope

GROUP_MIN=5
CATEGORIES={'support','technical','complaint','suggestion'}

def text_value(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise Rejected('invalid text')
    return value.strip()

@transaction.atomic
def propose(actor,title,description):
    lock_members(actor)
    return Initiative.objects.create(author_id=actor,title=text_value(title,120),description=text_value(description,2000))

@transaction.atomic
def vote(actor,pk):
    lock_members(actor)
    item=Initiative.objects.select_for_update(of=('self',)).filter(pk=pk,status='open',author__active=True).first()
    if not item: raise Rejected('not open')
    return InitiativeVote.objects.get_or_create(initiative=item,member_id=actor)[0]

@transaction.atomic
def publish_task(actor,pk):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    item=Initiative.objects.select_for_update(of=('self',)).filter(pk=pk,author__active=True).first()
    if not item: raise Rejected('not found')
    if item.listing_id: return item.listing
    if item.status!='open': raise Rejected('not open')
    # Explicit human decision; votes never execute code or automatically publish tasks.
    listing=Listing.objects.create(owner_id=actor,kind='freelance',title=item.title,
        description=item.description,capacity=1,expires_at=timezone.now()+timedelta(days=30))
    item.listing=listing
    item.status='published'
    item.save(update_fields=['listing','status'])
    return listing

@transaction.atomic
def create_group(actor,title,description):
    lock_members(actor)
    return LearningGroup.objects.create(organizer_id=actor,title=text_value(title,120),description=text_value(description,2000))

@transaction.atomic
def interest(actor,pk):
    lock_members(actor)
    group=LearningGroup.objects.select_for_update(of=('self',)).filter(pk=pk,status='forming',organizer__active=True).first()
    if not group or group.organizer_id==actor: raise Rejected('not eligible')
    return GroupInterest.objects.get_or_create(group=group,member_id=actor)[0]

@transaction.atomic
def start_group(actor,pk):
    lock_members(actor)
    group=LearningGroup.objects.select_for_update(of=('self',)).filter(pk=pk,organizer_id=actor).first()
    if not group: raise Rejected('not authorized')
    if group.status=='started': return group
    if group.status!='forming' or GroupInterest.objects.filter(group=group,member__active=True).count()<GROUP_MIN:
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
    ).order_by('-pk').values('id','title','description','status','listing_id','votes')[:50])
    groups=list(LearningGroup.objects.filter(organizer__active=True).annotate(
        count=Count('groupinterest',filter=Q(groupinterest__member__active=True),distinct=True)
    ).order_by('-pk').values('id','title','description','status','organizer_id','count')[:50])
    for g in groups:
        g['own']=g.pop('organizer_id')==actor
        g['ready']=g['count']>=GROUP_MIN
    return {'initiatives':initiatives,'groups':groups,'admin':member.role=='central_admin'}

@transaction.atomic
def report(actor,category,body):
    lock_members(actor)
    if category not in CATEGORIES: raise Rejected('invalid category')
    return SupportTicket.objects.create(author_id=actor,category=category,body=text_value(body,2000))

@transaction.atomic
def route_tickets(limit=50):
    # Serialize routing only. No private message payload leaves the database.
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[7412201])
        if not cur.fetchone()[0]: return 0
    admins=list(Member.objects.select_for_update(skip_locked=True).filter(active=True,role='central_admin').order_by('pk'))
    if not admins: return 0
    ids=[m.pk for m in admins]
    loads={i:0 for i in ids}
    for r in SupportTicket.objects.filter(status='open',assignee_id__in=ids).values('assignee_id').annotate(n=Count('pk')):
        loads[r['assignee_id']]=r['n']
    tickets=SupportTicket.objects.select_for_update(skip_locked=True,of=('self',)).filter(status='open').filter(
        Q(assignee__isnull=True)|Q(assignee__active=False)|~Q(assignee__role='central_admin')
    ).order_by('pk')[:limit]
    count=0
    for t in tickets:
        candidates=[i for i in ids if i!=t.author_id]
        if not candidates: continue
        i=min(candidates,key=lambda k:(loads[k],k))
        t.assignee_id=i
        t.save(update_fields=['assignee'])
        loads[i]+=1
        count+=1
    return count

@transaction.atomic
def tickets_for(actor):
    member=lock_members(actor)[actor]
    q=Q(author_id=actor)
    if member.role=='central_admin': q|=Q(assignee_id=actor)
    rows=list(SupportTicket.objects.filter(q).order_by('-pk').values('id','category','body','status','assignee_id')[:50])
    for r in rows:
        r['assigned_to_me']=r.pop('assignee_id')==actor and member.role=='central_admin'
    return rows

@transaction.atomic
def close_ticket(actor,pk):
    member=lock_members(actor)[actor]
    if member.role!='central_admin': raise Rejected('not authorized')
    n=SupportTicket.objects.filter(pk=pk,assignee_id=actor,status='open').exclude(author_id=actor).update(status='closed')
    if not n: raise Rejected('not authorized or closed')
