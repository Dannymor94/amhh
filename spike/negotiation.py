"""Participant-only discussion before an application is accepted.

No agreement, hire, terms amendment, acceptance or stage change is implied.
Closed/blocked/expired discussions remain readable by active participants.
"""
from datetime import timedelta
from uuid import UUID
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import Application,ApplicationMessage,Listing,Agreement,Member
from .services import Rejected,lock_members
from .conversations import MessageNonceConflict
from .contacts import blocked
from .search import listings,available_listings
from .notifications import notify
from .paging import page_rows

DAILY_LIMIT=100
THREAD_LIMIT=1000

def scope(actor,pk):
    row=Application.objects.filter(pk=pk).filter(Q(member_id=actor)|Q(listing__owner_id=actor)).select_related('listing','listing__owner','member').first()
    if row is None: raise Rejected('not found')
    return row

def writable(row):
    return (row.status=='pending' and row.member.active and row.listing.owner.active
        and not blocked(row.member_id,row.listing.owner_id)
        and available_listings().filter(pk=row.listing_id).exists())

@transaction.atomic
def page(actor,pk,number=1):
    lock_members(actor)
    row=scope(actor,pk)
    messages,pager=page_rows(ApplicationMessage.objects.filter(application_id=pk).order_by('-pk').values('pk','sender_id','body','created_at'),50,number)
    visible=row.listing.owner_id==actor or listings().filter(pk=row.listing_id).exists()
    agreement=Agreement.objects.filter(application_id=pk).values_list('pk',flat=True).first()
    from .avatars import participant_identities
    counterpart=row.member_id if row.listing.owner_id==actor else row.listing.owner_id
    identity=participant_identities(actor,{counterpart}).get(counterpart) or {}
    return {'counterpart':identity,'counterpart_label':identity.get('display_name') or identity.get('headline') or 'Собеседник','counterpart_avatar':identity.get('avatar_id'),'application_id':pk,'actor':actor,'listing_id':row.listing_id,'listing_visible':visible,
        'listing_title':row.listing.title if visible else '', 'status':row.status,'initial_reply':row.body,
        'stale':row.listing_content_revision!=row.listing.content_revision,
        'can_send':writable(row),'messages':list(reversed(messages)),'pager':pager,'agreement_id':agreement}

@transaction.atomic
def send(actor,pk,nonce,body):
    if not isinstance(nonce,UUID) or not isinstance(body,str) or not body.strip() or len(body)>2000: raise Rejected('invalid message')
    row=scope(actor,pk)
    owner=row.listing.owner_id;candidate=row.member_id
    lock_members(owner,candidate)
    listing=Listing.objects.select_for_update().filter(pk=row.listing_id,owner_id=owner).first()
    app=Application.objects.select_for_update().filter(pk=pk,listing_id=row.listing_id,member_id=candidate).first()
    if not listing or not app: raise Rejected('not found')
    # Serialize sends with accept/reject/edit/archive and contact-block operations.
    body=body.strip()
    prior=ApplicationMessage.objects.filter(application_id=pk,sender_id=actor,nonce=nonce).first()
    if prior:
        if prior.body!=body: raise MessageNonceConflict('nonce conflict')
        return prior
    if not writable(scope(actor,pk)): raise Rejected('discussion closed')
    if ApplicationMessage.objects.filter(application_id=pk).count()>=THREAD_LIMIT: raise Rejected('thread limit')
    if ApplicationMessage.objects.filter(sender_id=actor,created_at__gte=timezone.now()-timedelta(days=1)).count()>=DAILY_LIMIT: raise Rejected('daily message limit')
    item=ApplicationMessage.objects.create(application_id=pk,sender_id=actor,nonce=nonce,body=body)
    notify(candidate if actor==owner else owner,'application_message',pk,f'application-message:{item.pk}')
    return item
