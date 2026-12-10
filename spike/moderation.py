"""Object-specific report and independent, reversible visibility decision."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from .models import Listing,Profile,Member,SupportTicket,ContentReport
from .services import Rejected,lock_members
from .community import text_value
from .notifications import notify
from .opportunity_map import suppress_snapshot

def target_model(kind):
    if kind=='listing': return Listing,'owner_id'
    if kind=='profile': return Profile,'member_id'
    raise Rejected('invalid target')

def visible(kind,obj):
    return not obj.moderation_hidden and (obj.status=='active' and obj.expires_at>timezone.now() if kind=='listing' else (obj.discoverable or (obj.employer_discoverable and obj.employer_name)))

@transaction.atomic
def report(actor,kind,pk,body):
    model,owner_field=target_model(kind)
    target=model.objects.filter(pk=pk).values_list(owner_field,flat=True).first()
    if not target or target==actor: raise Rejected('not found')
    lock_members(actor,target)
    obj=model.objects.select_for_update().filter(pk=pk,**{owner_field:target}).first()
    if not obj or not visible(kind,obj): raise Rejected('not found')
    body=text_value(body,2000)
    prior=ContentReport.objects.filter(**{kind:obj},ticket__author_id=actor,ticket__status='open').first()
    if prior: return prior
    if SupportTicket.objects.filter(author_id=actor,category='content_report',created_at__gt=timezone.now()-timedelta(days=1)).count()>=5:
        raise Rejected('daily report limit')
    ticket=SupportTicket.objects.create(author_id=actor,conflict_member_id=target,category='content_report',body=body)
    return ContentReport.objects.create(ticket=ticket,**{kind:obj})

def seed(pk):
    row=ContentReport.objects.filter(pk=pk).values('ticket_id','ticket__author_id','ticket__conflict_member_id','listing_id','profile_id').first()
    if not row: raise Rejected('not found')
    return row

def target(row,locked=False):
    kind='listing' if row['listing_id'] else 'profile'
    model,owner_field=target_model(kind)
    qs=model.objects.all()
    if locked: qs=qs.select_for_update()
    obj=qs.filter(pk=row[kind+'_id'],**{owner_field:row['ticket__conflict_member_id']}).first()
    if not obj: raise Rejected('target changed')
    return kind,obj

@transaction.atomic
def inspect(actor,pk):
    row=seed(pk)
    ids={actor,row['ticket__author_id'],row['ticket__conflict_member_id']}
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(members)!=ids or not members[actor].active: raise Rejected('not authorized')
    member=members[actor]
    ticket=SupportTicket.objects.filter(pk=row['ticket_id']).first()
    if member.role!='central_admin' or ticket.assignee_id!=actor or actor in {ticket.author_id,ticket.conflict_member_id}: raise Rejected('not authorized')
    item=ContentReport.objects.get(pk=pk)
    kind,obj=target(row)
    # Withdrawn profiles / archived listings are not exposed through reports.
    public=Member.objects.filter(pk=ticket.conflict_member_id,active=True).exists() and (visible(kind,obj) or (obj.moderation_hidden and item.decision=='hide' and item.restored_at is None and ((obj.discoverable or (obj.employer_discoverable and obj.employer_name)) if kind=='profile' else obj.status=='active' and obj.expires_at>timezone.now())))
    resume_public=public and kind=='profile' and obj.discoverable
    company_public=public and kind=='profile' and obj.employer_discoverable
    appeal_exists=ContentReport.objects.filter(pk=pk,contentappeal__isnull=False).exists()
    return {'appeal_exists':appeal_exists,'item':item,'ticket':ticket,'kind':kind,'revision':obj.revision,'public':public,
        'title':obj.title if public and kind=='listing' else obj.headline if resume_public else 'Карточка компании' if company_public else '',
        'description':obj.description if public and kind=='listing' else obj.summary if resume_public else '',
        'employer_name':obj.company_name if public and kind=='listing' else obj.employer_name if company_public else '',
        'employer_about':obj.employer_about if company_public else '',
        'professional_fields':[(label,getattr(obj,key)) for label,key in [('Имя','display_name'),('Опыт','experience'),('Образование','education'),('Портфолио','portfolio'),('Интересы','interests'),('Записи опыта','resume_experience'),('Записи образования','resume_education'),('Проекты','resume_projects'),('Желаемая зарплата','desired_salary')]] if resume_public else [],
        'can_decide':ticket.status=='open' and not item.decision,'can_restore':item.decision=='hide' and not item.restored_at and obj.moderation_hidden and not appeal_exists}

@transaction.atomic
def decide(actor,pk,action,expected_revision,reason):
    if action not in {'hide','keep','restore'} or type(expected_revision) is not int: raise Rejected('invalid action')
    reason=text_value(reason,2000)
    row=seed(pk)
    ids={actor,row['ticket__author_id'],row['ticket__conflict_member_id']}
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(members)!=ids or not members[actor].active or members[actor].role!='central_admin' or actor in {row['ticket__author_id'],row['ticket__conflict_member_id']}: raise Rejected('not authorized')
    kind,obj=target(row,locked=True)
    ticket=SupportTicket.objects.select_for_update().filter(pk=row['ticket_id'],assignee_id=actor,category='content_report').first()
    item=ContentReport.objects.select_for_update().filter(pk=pk,ticket=ticket).first() if ticket else None
    if item is None or obj.revision!=expected_revision: raise Rejected('stale or forbidden')
    now=timezone.now()
    if action=='restore':
        if ContentReport.objects.filter(pk=pk,contentappeal__isnull=False).exists(): raise Rejected('independent appeal takes precedence')
        if ticket.status!='closed' or item.decision!='hide' or item.restored_at is not None or not obj.moderation_hidden: raise Rejected('not restorable')
        item.restored_at=now
        item.restore_reason=reason
        item.save(update_fields=['restored_at','restore_reason'])
        obj.moderation_hidden=False
    else:
        if ticket.status!='open' or item.decision: raise Rejected('already resolved')
        if action=='hide' and (not members[ticket.conflict_member_id].active or not visible(kind,obj)): raise Rejected('not visible')
        item.decision=action;item.reason=reason;item.decided_at=now
        item.save(update_fields=['decision','reason','decided_at'])
        ticket.status='closed';ticket.save(update_fields=['status'])
        if action=='hide': obj.moderation_hidden=True
    if action in {'hide','restore'}:
        obj.revision+=1
        obj.save(update_fields=['moderation_hidden','revision'])
        suppress_snapshot(markets=kind=='listing',profiles=kind=='profile')
        if members[ticket.conflict_member_id].active:
            notify(ticket.conflict_member_id,kind+'_moderation',obj.pk,f'content:{item.pk}:{action}')
    from .admin_actions import append
    append(actor,{'hide':'content_hidden','keep':'content_kept','restore':'content_restored'}[action],item.pk)
    return item
