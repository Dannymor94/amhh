"""Opt-in private introduction requests, not a general messaging service."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Member,Profile,ContactRequest,ContactBlock
from .services import lock_members,Rejected
from .paging import page_rows
from .notifications import notify

def blocked(a,b):
    return ContactBlock.objects.filter(Q(owner_id=a,target_id=b)|Q(owner_id=b,target_id=a)).exists()

def clean(value,required=True):
    if not isinstance(value,str) or len(value)>1000 or (required and not value.strip()): raise Rejected('invalid introduction')
    return value.strip()

@transaction.atomic
def profile_detail(actor,pk):
    lock_members(actor)
    p=Profile.objects.filter(pk=pk,member__active=True).filter(Q(member_id=actor)|Q(discoverable=True,moderation_hidden=False)).first()
    if not p: raise Rejected('not found')
    can_request=p.member_id!=actor and p.contact_opt_in and not blocked(actor,p.member_id) and not ContactRequest.objects.filter(sender_id=actor,recipient_id=p.member_id).exists()
    from .professional import public_ratings
    from .search import available_listings
    can_invite=p.member_id!=actor and p.contact_opt_in and p.discoverable and not p.moderation_hidden and not blocked(actor,p.member_id) and available_listings().filter(owner_id=actor,intent='hire').exists()
    ratings=public_ratings({p.member_id}).get(p.member_id,{})
    from .avatars import public_ids
    return {'person':p,'avatar_id':p.pk if p.pk in public_ids(actor,[p.pk],'person') else None,'skills':list(p.skills.order_by('name').values_list('name',flat=True)[:20]),'can_request':can_request,'own':p.member_id==actor,'public_ratings':list(ratings.values()),'can_invite':can_invite}

@transaction.atomic
def send_request(actor,pk,body):
    target=Profile.objects.filter(pk=pk).values_list('member_id',flat=True).first()
    if target is None or target==actor: raise Rejected('not found')
    lock_members(actor,target)
    p=Profile.objects.filter(pk=pk,member_id=target,discoverable=True,moderation_hidden=False,contact_opt_in=True).first()
    if not p or blocked(actor,target): raise Rejected('not available')
    body=clean(body)
    prior=ContactRequest.objects.filter(sender_id=actor,recipient_id=target).first()
    if prior:
        if prior.status=='pending' and prior.body==body: return prior
        raise Rejected('already requested')
    if ContactRequest.objects.filter(sender_id=actor,created_at__gt=timezone.now()-timedelta(days=1)).count()>=5: raise Rejected('daily contact limit')
    item=ContactRequest.objects.create(sender_id=actor,recipient_id=target,body=body)
    notify(target,'contact_request',item.pk,f'contact:{item.pk}:new')
    return item

@transaction.atomic
def decide(actor,pk,action,reply=''):
    seed=ContactRequest.objects.filter(pk=pk).values('sender_id','recipient_id').first()
    if not seed or action not in {'accept','decline','withdraw'}: raise Rejected('not found')
    if actor!=seed['sender_id' if action=='withdraw' else 'recipient_id']: raise Rejected('not authorized')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=set(seed.values())).order_by('pk')}
    if not members[actor].active: raise Rejected('inactive')
    item=ContactRequest.objects.select_for_update().get(pk=pk)
    status={'accept':'accepted','decline':'declined','withdraw':'withdrawn'}[action]
    reply=clean(reply,required=False) if action=='accept' else ''
    if item.status==status and item.reply==reply: return item
    if item.status!='pending': raise Rejected('already decided')
    if action=='accept' and (blocked(item.sender_id,item.recipient_id) or not all(m.active for m in members.values()) or not Profile.objects.filter(member_id=actor,discoverable=True,moderation_hidden=False,contact_opt_in=True).exists()): raise Rejected('contact disabled')
    item.status=status
    item.reply=reply
    item.save(update_fields=['status','reply','updated_at'])
    other=item.recipient_id if action=='withdraw' else item.sender_id
    if members[other].active: notify(other,'contact_result',item.pk,f'contact:{item.pk}:{status}')
    return item

@transaction.atomic
def page(actor,page=1):
    lock_members(actor)
    rows,pager=page_rows(ContactRequest.objects.filter(Q(sender_id=actor)|Q(recipient_id=actor)).order_by('-pk'),30,page)
    ids={row.recipient_id if row.sender_id==actor else row.sender_id for row in rows}
    profiles={p.member_id:p for p in Profile.objects.filter(member_id__in=ids,member__active=True,discoverable=True,moderation_hidden=False)}
    own_blocks=set(ContactBlock.objects.filter(owner_id=actor,target_id__in=ids).values_list('target_id',flat=True))
    for row in rows:
        row.other_id=row.recipient_id if row.sender_id==actor else row.sender_id
        row.other_profile=profiles.get(row.other_id)
        row.own_block=row.other_id in own_blocks
    return rows,pager


@transaction.atomic
def change_block(actor,kind,pk,action):
    if action not in {'block','unblock'}: raise Rejected('invalid action')
    if kind=='profile':
        target=Profile.objects.filter(pk=pk,member__active=True,discoverable=True,moderation_hidden=False).values_list('member_id',flat=True).first()
    elif kind=='contact':
        row=ContactRequest.objects.filter(pk=pk).filter(Q(sender_id=actor)|Q(recipient_id=actor)).values('sender_id','recipient_id').first()
        target=(row['recipient_id'] if row['sender_id']==actor else row['sender_id']) if row else None
    elif kind=='block' and action=='unblock':
        target=ContactBlock.objects.filter(pk=pk,owner_id=actor).values_list('target_id',flat=True).first()
    else: raise Rejected('not found')
    if target is None or target==actor: raise Rejected('not found')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in={actor,target}).order_by('pk')}
    if set(members)!={actor,target} or not members[actor].active: raise Rejected('not found')
    if kind=='profile' and (not members[target].active or not Profile.objects.filter(pk=pk,member_id=target,discoverable=True,moderation_hidden=False).exists()): raise Rejected('not found')
    if action=='unblock':
        ContactBlock.objects.filter(owner_id=actor,target_id=target).delete()
        return
    existing=ContactBlock.objects.filter(owner_id=actor,target_id=target).exists()
    if not existing and ContactBlock.objects.filter(owner_id=actor).count()>=1000: raise Rejected('block list limit')
    ContactBlock.objects.get_or_create(owner_id=actor,target_id=target)
    # No alert announcing a block. Pending intros are closed, history retained.
    now=timezone.now()
    ContactRequest.objects.filter(sender_id=actor,recipient_id=target,status='pending').update(status='withdrawn',updated_at=now)
    ContactRequest.objects.filter(sender_id=target,recipient_id=actor,status='pending').update(status='declined',updated_at=now)

@transaction.atomic
def blocks(actor,page=1):
    lock_members(actor)
    return page_rows(ContactBlock.objects.filter(owner_id=actor).order_by('-pk'),30,page)
