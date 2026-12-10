"""Independent owner appeal of a specific hide decision."""
from django.db import transaction
from django.utils import timezone
from .models import ContentReport,ContentAppeal,SupportTicket,Member
from .services import lock_members,Rejected
from .community import text_value
from .moderation import seed,target
from .notifications import notify
from .admin_actions import append
from .opportunity_map import suppress_snapshot
from .paging import page_rows

@transaction.atomic
def owner_page(actor,page=1):
    lock_members(actor)
    return page_rows(ContentReport.objects.filter(ticket__conflict_member_id=actor,decision='hide').order_by('-pk').values('id','listing_id','profile_id','decided_at','restored_at','contentappeal__id','contentappeal__decision'),30,page)

@transaction.atomic
def submit(actor,pk,reason):
    lock_members(actor)
    row=seed(pk)
    if row['ticket__conflict_member_id']!=actor: raise Rejected('not found')
    kind,obj=target(row,locked=True)
    source_ticket=SupportTicket.objects.select_for_update().filter(pk=row['ticket_id'],status='closed',assignee__isnull=False).first()
    source=ContentReport.objects.select_for_update().filter(pk=pk,decision='hide',restored_at__isnull=True).first()
    if not source_ticket or not source or not obj.moderation_hidden or ContentAppeal.objects.filter(source=source).exists(): raise Rejected('not appealable')
    reason=text_value(reason,2000)
    ticket=SupportTicket.objects.create(author_id=actor,conflict_member_id=source_ticket.assignee_id,category='content_appeal',body=reason)
    return ContentAppeal.objects.create(source=source,ticket=ticket)

def appeal_seed(pk):
    row=ContentAppeal.objects.filter(pk=pk).values('source_id','ticket_id','ticket__author_id','source__ticket__author_id','source__ticket__assignee_id').first()
    if not row: raise Rejected('not found')
    return row

def lock_review(actor,pk):
    row=appeal_seed(pk)
    ids={actor,row['ticket__author_id'],row['source__ticket__author_id'],row['source__ticket__assignee_id']}
    if None in ids: raise Rejected('invalid appeal')
    members={m.pk:m for m in Member.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
    if set(members)!=ids or not members[actor].active or members[actor].role!='central_admin' or actor in {row['ticket__author_id'],row['source__ticket__author_id'],row['source__ticket__assignee_id']}: raise Rejected('not authorized')
    source_row=seed(row['source_id'])
    kind,obj=target(source_row,locked=True)
    source_ticket=SupportTicket.objects.select_for_update().filter(pk=source_row['ticket_id'],status='closed',assignee_id=row['source__ticket__assignee_id']).first()
    ticket=SupportTicket.objects.select_for_update().filter(pk=row['ticket_id'],assignee_id=actor,category='content_appeal',author_id=row['ticket__author_id']).first()
    if not source_ticket or not ticket or ticket.author_id!=source_ticket.conflict_member_id: raise Rejected('not assigned')
    source=ContentReport.objects.select_for_update().get(pk=row['source_id'])
    case=ContentAppeal.objects.select_for_update().get(pk=pk)
    return case,ticket,source,kind,obj,members

@transaction.atomic
def inspect(actor,pk):
    case,ticket,source,kind,obj,members=lock_review(actor,pk)
    # Review current content only while owner has not independently withdrawn it.
    public=ticket.status=='open' and not case.decision and source.restored_at is None and obj.moderation_hidden and members[ticket.author_id].active and ((obj.discoverable or (obj.employer_discoverable and obj.employer_name)) if kind=='profile' else obj.status=='active' and obj.expires_at>timezone.now())
    resume_public=public and kind=='profile' and obj.discoverable
    company_public=public and kind=='profile' and obj.employer_discoverable
    return {'case':case,'ticket':ticket,'public':public,
        'title':obj.title if public and kind=='listing' else obj.headline if resume_public else 'Карточка компании' if company_public else '',
        'description':obj.description if public and kind=='listing' else obj.summary if resume_public else '',
        'employer_name':obj.company_name if public and kind=='listing' else obj.employer_name if company_public else '',
        'employer_about':obj.employer_about if company_public else '',
        'professional_fields':[(label,getattr(obj,key)) for label,key in [('Имя','display_name'),('Опыт','experience'),('Образование','education'),('Портфолио','portfolio'),('Интересы','interests'),('Записи опыта','resume_experience'),('Записи образования','resume_education'),('Проекты','resume_projects'),('Желаемая зарплата','desired_salary')]] if resume_public else [],
        'revision':obj.revision,'open':ticket.status=='open' and not case.decision}

@transaction.atomic
def resolve(actor,pk,decision,revision,reason):
    if decision not in {'upheld','restored'} or type(revision) is not int: raise Rejected('invalid decision')
    reason=text_value(reason,2000)
    case,ticket,source,kind,obj,members=lock_review(actor,pk)
    if ticket.status!='open' or case.decision or source.decision!='hide' or source.restored_at is not None or not obj.moderation_hidden or obj.revision!=revision: raise Rejected('stale appeal')
    now=timezone.now()
    if decision=='restored':
        source.restored_at=now
        source.restore_reason=reason
        source.save(update_fields=['restored_at','restore_reason'])
        obj.moderation_hidden=False
        obj.revision+=1
        obj.save(update_fields=['moderation_hidden','revision'])
        suppress_snapshot(markets=kind=='listing',profiles=kind=='profile')
    case.decision=decision;case.reason=reason;case.reviewer_id=actor;case.resolved_at=now
    case.save(update_fields=['decision','reason','reviewer','resolved_at'])
    ticket.status='closed';ticket.save(update_fields=['status'])
    append(actor,'content_appeal_reviewed',case.pk)
    if members[ticket.author_id].active: notify(ticket.author_id,'content_appeal_result',case.pk,f'content-appeal:{case.pk}:result')
    return case
