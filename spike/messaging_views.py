"""Read-only conversation index, using existing participant permissions."""
from django.db import transaction
from django.db.models import Q,OuterRef,Subquery,Exists
from django.db.models.functions import Greatest
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from .models import Application,ApplicationMessage,Message
from .services import Rejected,lock_members
from .search import listings
from .paging import page_rows
from .views import actor_id,denied

@transaction.atomic
def conversation_index(actor,number=1):
    lock_members(actor)
    early=ApplicationMessage.objects.filter(application_id=OuterRef('pk')).order_by('-pk')
    later=Message.objects.filter(agreement__application_id=OuterRef('pk')).order_by('-pk')
    visible=listings().filter(pk=OuterRef('listing_id'))
    rows=Application.objects.filter(Q(member_id=actor)|Q(listing__owner_id=actor)).filter(
        Q(status='pending')|Q(agreement__isnull=False)|Exists(early)).annotate(
        early_at=Subquery(early.values('created_at')[:1]),later_at=Subquery(later.values('created_at')[:1]),
        latest=Greatest('early_at','later_at'),visible=Exists(visible)).order_by(
        '-latest','-pk').values('id','status','listing__title','listing__owner_id','listing__kind','agreement__id','agreement__status','latest','visible')
    # PostgreSQL DESC places nulls first by default; active conversations with messages first.
    from django.db.models import F
    rows=rows.order_by(F('latest').desc(nulls_last=True),'-pk')
    result,pager=page_rows(rows,30,number)
    for row in result:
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
