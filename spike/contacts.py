"""Opt-in private introduction requests, not a general messaging service."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Member,Profile,ContactRequest
from .services import lock_members,Rejected
from .paging import page_rows
from .notifications import notify

def clean(value,required=True):
    if not isinstance(value,str) or len(value)>1000 or (required and not value.strip()): raise Rejected('invalid introduction')
    return value.strip()

@transaction.atomic
def profile_detail(actor,pk):
    lock_members(actor)
    p=Profile.objects.filter(pk=pk,member__active=True).filter(Q(member_id=actor)|Q(discoverable=True,moderation_hidden=False)).first()
    if not p: raise Rejected('not found')
    can_request=p.member_id!=actor and p.contact_opt_in and not ContactRequest.objects.filter(sender_id=actor,recipient_id=p.member_id).exists()
    return {'person':p,'skills':list(p.skills.order_by('name').values_list('name',flat=True)[:20]),'can_request':can_request,'own':p.member_id==actor}

@transaction.atomic
def send_request(actor,pk,body):
    target=Profile.objects.filter(pk=pk).values_list('member_id',flat=True).first()
    if target is None or target==actor: raise Rejected('not found')
    lock_members(actor,target)
    p=Profile.objects.filter(pk=pk,member_id=target,discoverable=True,moderation_hidden=False,contact_opt_in=True).first()
    if not p: raise Rejected('not available')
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
    if action=='accept' and (not all(m.active for m in members.values()) or not Profile.objects.filter(member_id=actor,discoverable=True,moderation_hidden=False,contact_opt_in=True).exists()): raise Rejected('contact disabled')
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
    for row in rows:
        row.other_id=row.recipient_id if row.sender_id==actor else row.sender_id
        row.other_profile=profiles.get(row.other_id)
    return rows,pager
