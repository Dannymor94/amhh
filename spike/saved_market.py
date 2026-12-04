"""Private bookmarks and explicit saved filters; no implicit subscriptions."""
from urllib.parse import urlencode
from django.db import transaction
from django.db.models import Q
from .models import FavoriteListing,SavedSearch,Listing
from .services import lock_members,Rejected
from .search import listings,search_filters
from .market_contract import LABELS
from .paging import page_rows
from .market_metadata import KEYS,metadata

@transaction.atomic
def favorite(actor,pk,action):
    lock_members(actor)
    if action=='remove':
        FavoriteListing.objects.filter(member_id=actor,listing_id=pk).delete()
        return
    if action!='add': raise Rejected('invalid action')
    if not listings().filter(pk=pk).exclude(owner_id=actor).exists(): raise Rejected('not found')
    if FavoriteListing.objects.filter(member_id=actor,listing_id=pk).exists(): return
    if FavoriteListing.objects.filter(member_id=actor).count()>=200: raise Rejected('favorite limit')
    FavoriteListing.objects.create(member_id=actor,listing_id=pk)

@transaction.atomic
def save_search(actor,q,kind,side,fmt,filters=None):
    lock_members(actor)
    try:
        q,kind,side,fmt=search_filters(q,kind,side,fmt)
        extra=metadata(filters or {},search=True)
    except ValueError as exc: raise Rejected('invalid filters') from exc
    params={'query':q,'kind':kind,'side':side,'format':fmt,**extra}
    prior=SavedSearch.objects.filter(member_id=actor,**params).first()
    if prior: return prior
    if SavedSearch.objects.filter(member_id=actor).count()>=30: raise Rejected('saved search limit')
    return SavedSearch.objects.create(member_id=actor,**params)

@transaction.atomic
def remove_search(actor,pk):
    lock_members(actor)
    if not SavedSearch.objects.filter(member_id=actor,pk=pk).exists(): raise Rejected('not found')
    SavedSearch.objects.filter(member_id=actor,pk=pk).delete()

@transaction.atomic
def page(actor,favorite_page=1,search_page=1):
    lock_members(actor)
    favorites,fp=page_rows(FavoriteListing.objects.filter(member_id=actor).order_by('-pk'),30,favorite_page)
    visible={row['id']:row for row in listings().filter(pk__in=[x.listing_id for x in favorites]).values('id','title','intent','price_text')}
    for row in favorites:
        row.visible=visible.get(row.listing_id)
        if row.visible: row.visible['intent_label']=LABELS[row.visible['intent']]
    searches,sp=page_rows(SavedSearch.objects.filter(member_id=actor).order_by('-pk'),15,search_page)
    for row in searches: row.query_string=urlencode({'q':row.query,'kind':row.kind,'side':row.side,'format':row.format,**{k:getattr(row,k) for k in KEYS}})
    return {'favorites':favorites,'favorite_pager':fp,'searches':searches,'search_pager':sp}
