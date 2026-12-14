"""Agreement-scoped private messages and reciprocal outcome reviews."""
from uuid import UUID
from django.db import transaction
from django.db.models import Q
from .models import Agreement, Message, Review, Gratitude, Confirmation, TermsRevision, TermsApproval
from .market_contract import evidence_for_agreement
from .services import lock_members, Rejected
from .paging import page_rows

class MessageNonceConflict(Rejected): pass

def parties(row):
    return {row.application.member_id,row.application.listing.owner_id}

def scope(pk,actor,write=False):
    row=Agreement.objects.select_related('application__listing').filter(pk=pk).filter(
        Q(application__member_id=actor)|Q(application__listing__owner_id=actor)).first()
    if row is None: raise Rejected('not found')
    members=parties(row)
    lock_members(*(members if write else {actor}))
    if write:
        row=Agreement.objects.select_for_update().get(pk=pk)
        if parties(row)!=members: raise Rejected('not authorized')
    return row

@transaction.atomic
def thread(pk,actor,page=1):
    row=scope(pk,actor)
    # Both sources belong to the same already-authorized application.
    # UNION ALL preserves equal messages; stage + primary key break timestamp ties.
    from django.db.models import Value,IntegerField
    from .models import ApplicationMessage
    fields=('sender_id','body','created_at','stage','pk')
    early=ApplicationMessage.objects.filter(application_id=row.application_id).order_by().annotate(stage=Value(0,output_field=IntegerField())).values(*fields)
    later=Message.objects.filter(agreement=row).order_by().annotate(stage=Value(1,output_field=IntegerField())).values(*fields)
    messages,pager=page_rows(early.union(later,all=True).order_by('-created_at','-stage','-pk'),100,page)
    reviews=list(Review.objects.filter(agreement=row).values('author_id','score','body','aggregate_consent'))
    reviewed=any(r['author_id']==actor for r in reviews)
    both=parties(row)<=set(r['author_id'] for r in reviews)
    evidence=evidence_for_agreement(row,actor)
    pending=TermsRevision.objects.filter(agreement=row,revision=row.revision,status='pending').first()
    approved=bool(pending and TermsApproval.objects.filter(proposal=pending,member_id=actor).exists())
    from .models import Member,CancellationProposal,AgreementMilestone
    cancellation=CancellationProposal.objects.filter(agreement=row,status='pending').first()
    mutual_cancelled=CancellationProposal.objects.filter(agreement=row,status='accepted').exists()
    counterpart_active=Member.objects.filter(pk__in=parties(row)-{actor},active=True).exists()
    from django.utils import timezone
    milestones=list(AgreementMilestone.objects.filter(agreement=row).order_by('pk')[:20])
    for item in milestones: item.overdue=bool(item.due_date and item.due_date<timezone.localdate() and item.status in {'planned','submitted'})
    from .avatars import participant_identities
    counterpart=next(iter(parties(row)-{actor}))
    identity=participant_identities(actor,{counterpart}).get(counterpart) or {}
    return {'counterpart':identity,'counterpart_label':identity.get('display_name') or identity.get('headline') or 'Собеседник','counterpart_avatar':identity.get('avatar_id'), 'milestones':milestones,'milestone_editable':counterpart_active and row.status=='active' and cancellation is None,'cancellation':cancellation,'mutual_cancelled':mutual_cancelled,'counterpart_active':counterpart_active,'evidence':evidence,'confirmed':Confirmation.objects.filter(agreement=row,revision=row.revision,member_id=actor).exists(),
            'proposal':pending,'approved':approved,'agreement':{'id':row.pk,'application_id':row.application_id,'status':row.status,'revision':row.revision,'terms':row.terms},
            'initial_reply':row.application.body,'messages':list(reversed(messages)),'message_pager':pager,'actor':actor,'reviewed':reviewed,
            'thanked':Gratitude.objects.filter(agreement=row,member_id=actor).exists(),
            'reviews':reviews if both else [r for r in reviews if r['author_id']==actor]}

@transaction.atomic
def send(pk,actor,nonce,body):
    row=scope(pk,actor,write=True)
    if row.status not in {'active','amending','completed'}: raise Rejected('not writable')
    if not isinstance(nonce,UUID) or not isinstance(body,str) or not body.strip() or len(body)>2000:
        raise Rejected('invalid message')
    item,created=Message.objects.get_or_create(agreement=row,sender_id=actor,nonce=nonce,defaults={'body':body.strip()})
    if not created and item.body!=body.strip(): raise MessageNonceConflict('nonce conflict')
    if created:
        from .notifications import notify
        other=next(iter(parties(row)-{actor}))
        notify(other,'message',row.pk,f'message:{item.pk}')
    return item

@transaction.atomic
def review(pk,actor,score,body,aggregate_consent=False):
    row=scope(pk,actor,write=True)
    if row.status!='completed' or type(score) is not int or not 1<=score<=5 or not isinstance(body,str) or len(body)>2000 or type(aggregate_consent) is not bool:
        raise Rejected('not reviewable')
    item,created=Review.objects.get_or_create(agreement=row,author_id=actor,defaults={'score':score,'body':body.strip(),'aggregate_consent':aggregate_consent})
    if not created and (item.score!=score or item.body!=body.strip()): raise Rejected('review already submitted')
    return item

@transaction.atomic
def review_visibility(pk,actor,consent):
    # Withdrawal remains possible when the counterpart is inactive.
    if type(consent) is not bool: raise Rejected('invalid consent')
    row=scope(pk,actor)
    if row.status!='completed': raise Rejected('not reviewable')
    item=Review.objects.select_for_update().filter(agreement_id=pk,author_id=actor).first()
    if item is None: raise Rejected('not found')
    item.aggregate_consent=consent
    item.save(update_fields=['aggregate_consent'])
    return item
