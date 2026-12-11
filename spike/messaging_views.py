"""Read-only conversation index, using existing participant permissions."""
from django.db import transaction
from django.db.models import Q,OuterRef,Subquery,Exists
from django.db.models.functions import Greatest,Substr
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .models import Application,ApplicationMessage,Message,Notification
from .services import Rejected,lock_members
from .search import listings
from .paging import page_rows
from .views import actor_id,denied

@transaction.atomic
def conversation_index(actor,number=1):
    lock_members(actor)
    early=ApplicationMessage.objects.filter(application_id=OuterRef('pk')).order_by('-created_at','-pk')
    later=Message.objects.filter(agreement__application_id=OuterRef('pk')).order_by('-pk')
    visible=listings().filter(pk=OuterRef('listing_id'))
    unread=Notification.objects.filter(member_id=actor,read_at__isnull=True)
    early_unread=unread.filter(kind='application_message',object_id=OuterRef('pk'))
    later_unread=unread.filter(kind='message',object_id=OuterRef('agreement__id'))
    rows=Application.objects.filter(Q(member_id=actor)|Q(listing__owner_id=actor)).filter(
        Q(status='pending')|Q(agreement__isnull=False)|Exists(early)).annotate(
        early_at=Subquery(early.values('created_at')[:1]),later_at=Subquery(later.values('created_at')[:1]),
        early_preview=Subquery(early.annotate(snippet=Substr('body',1,121)).values('snippet')[:1]),
        later_preview=Subquery(later.annotate(snippet=Substr('body',1,121)).values('snippet')[:1]),
        latest=Greatest('early_at','later_at'),visible=Exists(visible),early_unread=Exists(early_unread),later_unread=Exists(later_unread)).order_by(
        '-latest','-pk').values('id','status','listing__title','listing__owner_id','member_id','listing__kind','agreement__id','agreement__status','latest','visible','early_unread','later_unread','early_at','later_at','early_preview','later_preview')
    # PostgreSQL DESC places nulls first by default; active conversations with messages first.
    from django.db.models import F
    rows=rows.order_by(F('latest').desc(nulls_last=True),'-pk')
    result,pager=page_rows(rows,30,number)
    from .avatars import participant_identities
    identities=participant_identities(actor,{r['member_id'] if r['listing__owner_id']==actor else r['listing__owner_id'] for r in result})
    from .models import ContactBlock,Member
    counterpart_ids={r['member_id'] if r['listing__owner_id']==actor else r['listing__owner_id'] for r in result}
    active_ids=set(Member.objects.filter(pk__in=counterpart_ids,active=True).values_list('pk',flat=True))
    blocks=ContactBlock.objects.filter(Q(owner_id=actor,target_id__in=counterpart_ids)|Q(target_id=actor,owner_id__in=counterpart_ids)).values_list('owner_id','target_id')
    blocked_ids={b if a==actor else a for a,b in blocks}
    for row in result:
        other=row['member_id'] if row['listing__owner_id']==actor else row['listing__owner_id']
        row['counterpart']=identities.get(other)
        early_at,later_at=row.pop('early_at'),row.pop('later_at')
        early_text,later_text=row.pop('early_preview'),row.pop('later_preview')
        preview=later_text if later_at and (not early_at or later_at>=early_at) else early_text
        # Keep snippets off the index for blocked or unavailable counterparts, or hidden publications.
        row['preview']=''
        if other in active_ids and other not in blocked_ids and row['visible'] and preview:
            preview=' '.join(preview.split())
            row['preview']=preview[:120]+('…' if len(preview)>120 else '')
        identity=row['counterpart'] or {}
        row['counterpart_label']=identity.get('display_name') or identity.get('headline') or 'Собеседник'
        row['counterpart_avatar']=identity.get('avatar_id')
        row['has_unread']=row.pop('early_unread') or row['later_unread']
        row.pop('later_unread')
        row.pop('member_id')
        if row['listing__owner_id']!=actor and not row['visible']:
            row['listing__title']=''
        row['is_owner']=row.pop('listing__owner_id')==actor
    return result,pager

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=conversation_index(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/messages.html',{'rows':rows,'pager':pager})
