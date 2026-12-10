"""Narrow authenticated HTTP seam; no public signup or production UI."""
import json
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from .models import Member, Agreement
from .services import read_agreement, confirm, Rejected

def actor_id(request):
    if not request.user.is_authenticated or not request.user.is_active:
        return None
    return Member.objects.filter(user_id=request.user.pk, active=True).values_list('pk',flat=True).first()

def denied():
    return JsonResponse({'error':'not found'},status=404)

@never_cache
@require_GET
@ensure_csrf_cookie
def agreement_detail(request, pk):
    actor = actor_id(request)
    if actor is None:
        return denied()
    try:
        return JsonResponse(read_agreement(pk, actor))
    except Rejected:
        return denied()

@never_cache
@csrf_protect
@require_POST
def agreement_confirm(request, pk):
    actor = actor_id(request)
    if actor is None:
        return denied()
    if request.content_type != 'application/json' or len(request.body) > 1024:
        return JsonResponse({'error':'invalid request'},status=400)
    try:
        data = json.loads(request.body)
        if not isinstance(data,dict) or not {'revision'} <= set(data) <= {'revision','evidence'} or type(data['revision']) is not int or data['revision'] < 1 or ('evidence' in data and not isinstance(data['evidence'],str)):
            raise ValueError()
    except (ValueError, UnicodeError):
        return JsonResponse({'error':'invalid request'},status=400)
    try:
        row = confirm(pk, actor, data['revision'], data.get('evidence'))
        return JsonResponse({'id':row.pk,'status':row.status,'revision':row.revision})
    except (Rejected, Agreement.DoesNotExist):
        return denied()

from django.shortcuts import render, redirect
from .search import discover, visible_listing
from .services import apply
from .models import Listing

@never_cache
@require_GET
def opportunities(request):
    actor = actor_id(request)
    if actor is None:
        return denied()
    q = request.GET.get('q','').strip()
    kind = request.GET.get('kind','all')
    side = request.GET.get('side',{'work':'offer','freelance':'demand','learning':'offer'}.get(kind,'all'))
    fmt = request.GET.get('format','all')
    try:
        from .search import search_filters,DIRECTORIES
        q,kind,side,fmt=search_filters(q,kind,side,fmt)
        from .market_metadata import metadata,MODES,UNITS
        extra=metadata(request.GET,search=True)
        results = discover(actor,q,kind,side,fmt,request.GET.get('listing_page',1),request.GET.get('profile_page',1),extra)
    except Rejected:
        return denied()
    except ValueError:
        return render(request,'spike/search_error.html',status=400)
    return render(request,'spike/opportunities.html',{'q':q,'kind':kind,'side':side,'fmt':fmt,'extra':extra,'pay_modes':MODES,'pay_units':UNITS,'directory':kind in DIRECTORIES,**results})

@never_cache
@require_GET
@ensure_csrf_cookie
def listing_detail(request, pk):
    actor = actor_id(request)
    if actor is None:
        return denied()
    try:
        listing = visible_listing(actor,pk)
    except Rejected:
        return denied()
    return render(request,'spike/listing_detail.html',{'listing':listing})

@never_cache
@csrf_protect
@require_POST
def listing_apply(request, pk):
    actor = actor_id(request)
    if actor is None:
        return denied()
    try:
        revision=request.POST.get('content_revision')
        if revision is None:
            # Legacy clients may apply only to never-edited content.
            revision='0'
        if not revision.isascii() or not revision.isdecimal() or len(revision)>19: return denied()
        if request.POST.get('action')=='reconfirm':
            from .services import reconfirm_application
            reconfirm_application(pk,actor,int(revision))
        else: apply(pk,actor,request.POST.get('body',''),int(revision))
    except (Rejected,Listing.DoesNotExist):
        return denied()
    return redirect('listing_detail',pk=pk)

from .operations import operations_summary

@never_cache
@require_GET
def operations_dashboard(request):
    actor = actor_id(request)
    if actor is None:
        return denied()
    try:
        summary = operations_summary(actor)
    except Rejected:
        return denied()
    return render(request,'spike/operations.html',summary)

@never_cache
@require_GET
def more(request):
    if actor_id(request) is None: return denied()
    return render(request,'spike/more.html')
