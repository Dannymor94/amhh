"""Conservative offline synthetic-only minimization; shared records are a hard stop."""
import hashlib
import hmac
import json
from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model,SESSION_KEY
from django.contrib.sessions.models import Session
from django.db import connection,transaction
from django.db.models import Q
from django.utils import timezone
from . import models as m
from .services import Rejected

MAX_ROWS=5000
# Explicit schema coverage. Any added model or Member FK requires a new review.
MODELS={'member','listing','application','agreement','confirmation','outboxevent','eventreceipt','recoveryaction','workerheartbeat','termsrevision','termsapproval','skill','profile','message','review','initiative','initiativevote','learninggroup','groupinterest','gratitude','supportticket','invitation','membershipdecision','notification','automationrules','agreementdispute','initiativedecision','marketsubscription','recurringneed','marketsnapshot','authattemptbucket','recoverycode','privacyrequest','adminaction','financereport','initiativereviewgrant','initiativeacceptance','ticketappeal','requestbudgetbucket','contactrequest','contentreport','contactblock','adminhandover','favoritelisting','savedsearch','cancellationproposal','agreementmilestone','tickethandoff','contentappeal','marketweek','budgetplan','financereview','candidateinvitation','applicationmessage','resumedraft','avatar'}
PERSONAL={('avatar','member'),('resumedraft','member'),('favoritelisting','member'),('savedsearch','member'),('profile','member'),('listing','owner'),('marketsubscription','member'),('recoverycode','member'),('notification','member')}
RETAIN={('invitation','used_by'),('membershipdecision','member'),('privacyrequest','member')}
SHARED={('applicationmessage','sender'),('candidateinvitation','candidate'),('financereview','reviewer'),('budgetplan','author'),('budgetplan','reviewer'),('contentappeal','reviewer'),('tickethandoff','source'),('tickethandoff','target'),('agreementmilestone','proposed_by'),('agreementmilestone','responsible'),('cancellationproposal','proposed_by'),('adminhandover','source'),('adminhandover','target'),('contactblock','owner'),('contactblock','target'),('contactrequest','sender'),('contactrequest','recipient'),('application','member'),('confirmation','member'),('recoveryaction','actor'),('termsrevision','proposed_by'),('termsapproval','member'),('message','sender'),('review','author'),('initiative','author'),('initiativevote','member'),('learninggroup','organizer'),('groupinterest','member'),('gratitude','member'),('supportticket','author'),('supportticket','assignee'),('supportticket','conflict_member'),('invitation','issuer'),('membershipdecision','reviewer'),('agreementdispute','resolver'),('initiativedecision','reviewer'),('privacyrequest','acknowledged_by'),('adminaction','actor'),('financereport','publisher'),('initiativereviewgrant','grantor'),('initiativereviewgrant','reviewer'),('initiativeacceptance','reviewer'),('ticketappeal','reviewer')}

def schema():
    models=list(apps.get_app_config('spike').get_models())
    if {x._meta.model_name for x in models}!=MODELS:
        raise Rejected('schema review required')
    refs={(model._meta.model_name,field.name) for model in models for field in model._meta.fields if field.is_relation and field.related_model is m.Member}
    if refs!=PERSONAL|RETAIN|SHARED:
        raise Rejected('relationship review required')
    user=get_user_model()
    user_refs={(model._meta.label_lower,field.name) for model in apps.get_models() for field in model._meta.fields if field.is_relation and field.related_model is user}
    if user_refs!={('spike.member','user')}:
        raise Rejected('auth relationship review required')
    return models

def lock_tables(models):
    # Offline maintenance: stop web and worker first. NOWAIT prevents waiting
    # on concurrent writes; no locks on neighboring databases or global objects.
    tables={x._meta.db_table for x in [*models,get_user_model(),Session]}
    for model in [*models,get_user_model()]:
        tables.update(field.remote_field.through._meta.db_table for field in model._meta.local_many_to_many)
    sql=', '.join(connection.ops.quote_name(t) for t in sorted(tables))
    with connection.cursor() as cur:
        if connection.vendor!='postgresql': raise Rejected('postgresql required')
        cur.execute('SELECT pg_try_advisory_xact_lock(7412213)')
        if not cur.fetchone()[0]: raise Rejected('maintenance already running')
        cur.execute('LOCK TABLE '+sql+' IN SHARE ROW EXCLUSIVE MODE NOWAIT')

def bounded_ids(qs):
    ids=list(qs.order_by('pk').values_list('pk',flat=True)[:MAX_ROWS+1])
    if len(ids)>MAX_ROWS: raise Rejected('maintenance size limit')
    return ids

def collect_sessions(uid):
    sessions=list(Session.objects.order_by('pk')[:MAX_ROWS+1])
    if len(sessions)>MAX_ROWS: raise Rejected('session inventory size limit')
    return [s.pk for s in sessions if str(s.get_decoded().get(SESSION_KEY,''))==str(uid)]

def plan_digest(data):
    return hmac.new(settings.SECRET_KEY.encode(),json.dumps(data,sort_keys=True,separators=(',',':'),default=str).encode(),hashlib.sha256).hexdigest()

@transaction.atomic
def _minimize(request_id,confirmation=None):
    """Internal engine; sole operational caller is guarded ops.privacy_stage."""
    models=schema()
    lock_tables(models)
    request=m.PrivacyRequest.objects.select_related('member','member__user','acknowledged_by').filter(pk=request_id,status='acknowledged').first()
    if request is None: raise Rejected('acknowledged request required')
    member=request.member
    reviewer=request.acknowledged_by
    if not reviewer or reviewer.pk==member.pk or not reviewer.active or reviewer.role!='central_admin':
        raise Rejected('independent active central admin required')
    user=member.user
    if member.minimized_at is not None or member.role!='member' or not user or not user.username.startswith('synthetic_privacy_') or user.is_staff or user.is_superuser or user.groups.exists() or user.user_permissions.exists():
        raise Rejected('designated ordinary synthetic fixture required')
    blockers=[]
    for name,field in sorted(SHARED):
        model=apps.get_model('spike',name)
        if model.objects.filter(**{field+'_id':member.pk}).exists():
            blockers.append(name+'.'+field)
    listings=m.Listing.objects.filter(owner=member)
    listing_ids=bounded_ids(listings)
    if m.Application.objects.filter(listing_id__in=listing_ids).exists(): blockers.append('listing.applications')
    if m.CandidateInvitation.objects.filter(listing_id__in=listing_ids).exists(): blockers.append('listing.candidate_invitations')
    if m.Initiative.objects.filter(listing_id__in=listing_ids).exists(): blockers.append('listing.initiative')
    if m.ContentReport.objects.filter(listing_id__in=listing_ids).exists() or m.ContentReport.objects.filter(profile__member=member).exists(): blockers.append('content_report.target')
    base={'request':request.pk,'status':'blocked' if blockers else 'ready','blockers':sorted(blockers)}
    if blockers:
        if confirmation is not None: raise Rejected('shared records require separate approved policy')
        return base
    profiles=bounded_ids(m.Profile.objects.filter(member=member))
    drafts=list(m.ResumeDraft.objects.filter(member=member).values_list('pk','revision'))
    avatars=list(m.Avatar.objects.filter(member=member).order_by('pk').values_list('pk','version'))
    watches=bounded_ids(m.MarketSubscription.objects.filter(member=member))
    skill_ids=set(bounded_ids(m.Skill.objects.filter(profile__pk__in=profiles).distinct()))
    skill_ids.update(bounded_ids(m.Skill.objects.filter(listing__pk__in=listing_ids).distinct()))
    skill_ids.update(bounded_ids(m.Skill.objects.filter(marketsubscription__pk__in=watches).distinct()))
    own_notices=bounded_ids(m.Notification.objects.filter(member=member))
    derived=bounded_ids(m.Notification.objects.filter(Q(kind__in=['market_match','listing_due','market_repeat'],object_id__in=listing_ids)|Q(kind='new_member',object_id=member.pk)).exclude(member=member))
    favorites=bounded_ids(m.FavoriteListing.objects.filter(Q(member=member)|Q(listing_id__in=listing_ids)))
    searches=bounded_ids(m.SavedSearch.objects.filter(member=member))
    sessions=collect_sessions(user.pk)
    recurring=bounded_ids(m.RecurringNeed.objects.filter(listing_id__in=listing_ids))
    recovery=bounded_ids(m.RecoveryCode.objects.filter(member=member))
    counts={'avatars':len(avatars),'resume_drafts':len(drafts),'profiles':len(profiles),'listings':len(listing_ids),'subscriptions':len(watches),'notifications':len(own_notices),'derived_listing_notifications':len(derived),'sessions':len(sessions),'recurrences':len(recurring),'recovery_codes':len(recovery),'candidate_unused_skills':len(skill_ids),'auth_accounts':1,'favorites_and_derived':len(favorites),'saved_searches':len(searches)}
    token=plan_digest({'request':request.pk,'request_updated':request.updated_at,'member':member.pk,'user':user.pk,'reviewer':reviewer.pk,'ids':[profiles,drafts,avatars,listing_ids,watches,own_notices,derived,sessions,recurring,recovery,sorted(skill_ids),favorites,searches]})
    if confirmation is None: return dict(base,counts=counts,confirmation=token)
    if not isinstance(confirmation,str) or not hmac.compare_digest(token,confirmation): raise Rejected('plan changed or confirmation invalid')
    # Only independently owned records and explicitly derived system notices.
    m.FavoriteListing.objects.filter(pk__in=favorites).delete()
    m.SavedSearch.objects.filter(pk__in=searches).delete()
    m.Notification.objects.filter(pk__in=own_notices+derived).delete()
    m.RecurringNeed.objects.filter(pk__in=recurring).delete()
    m.MarketSubscription.objects.filter(pk__in=watches).delete()
    m.RecoveryCode.objects.filter(pk__in=recovery).delete()
    m.Avatar.objects.filter(member=member).delete()
    m.ResumeDraft.objects.filter(member=member).delete()
    m.Profile.objects.filter(pk__in=profiles).delete()
    m.Listing.objects.filter(pk__in=listing_ids).delete()
    removed_skills,_=m.Skill.objects.filter(pk__in=skill_ids,profile__isnull=True,listing__isnull=True,marketsubscription__isnull=True).delete()
    Session.objects.filter(pk__in=sessions).delete()
    now=timezone.now()
    member.active=False
    member.unit=0
    member.support_until=None
    member.support_release=False
    member.user=None
    member.minimized_at=now
    member.self_registered_at=None
    member.registration_reviewed_at=None
    member.registration_policy_version=''
    member.registration_policy_digest=''
    member.registration_adult_declared=False
    member.save(update_fields=['active','unit','support_until','support_release','user','minimized_at','self_registered_at','registration_reviewed_at','registration_policy_version','registration_policy_digest','registration_adult_declared'])
    user.delete()
    from .opportunity_map import suppress_snapshot
    suppress_snapshot(markets=True,profiles=True)
    from .metrics import clear_history
    clear_history(now)
    request.status='minimized'
    request.save(update_fields=['status','updated_at'])
    from .admin_actions import append
    append(reviewer.pk,'privacy_minimized',request.pk)
    return dict(base,status='minimized',counts=counts,unused_skills_removed=removed_skills,backup_erasure=False,full_erasure=False)
