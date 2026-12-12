from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .notifications import inbox_page,mark_read

@never_cache
@require_GET
def page(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: data=inbox_page(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/inbox.html',data)

@never_cache
@csrf_protect
@require_POST
def read(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: mark_read(actor,pk)
    except Rejected: return denied()
    try: number=int(request.POST.get('page',1))
    except (ValueError,TypeError): number=1
    return redirect(reverse('inbox',query={'page':number}) if 1<number<=2147483647 else reverse('inbox'))

@never_cache
@csrf_protect
@require_POST
def read_all(request):
    actor=actor_id(request)
    if actor is None: return denied()
    from .notifications import mark_all_read
    try: mark_all_read(actor)
    except Rejected: return denied()
    return redirect('inbox')


@never_cache
@csrf_protect
@require_POST
def chat_read(request,pk):
    from django.http import JsonResponse
    from .notifications import mark_chat_read
    actor=actor_id(request)
    if actor is None: return denied()
    def number(value):
        if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>19 or not 1<=int(value)<=9223372036854775807:
            raise ValueError('invalid id')
        return int(value)
    try:
        early=request.POST.getlist('early')
        later=request.POST.getlist('later')
        if len(early)+len(later)>100: raise ValueError('too many messages')
        agreement=number(request.POST['agreement']) if request.POST.get('agreement') else None
        count=mark_chat_read(actor,pk,agreement,[number(v) for v in early],[number(v) for v in later])
    except (ValueError,Rejected): return denied()
    from .models import Notification
    unread=len(list(Notification.objects.filter(member_id=actor,read_at__isnull=True).order_by('pk').values_list('pk',flat=True)[:100]))
    return JsonResponse({'updated':count,'unread':unread})


@never_cache
@csrf_protect
@require_POST
def open_notice(request,pk):
    from django.db import transaction
    from .models import Notification
    from .services import lock_members
    actor=actor_id(request)
    if actor is None: return denied()
    with transaction.atomic():
        try: lock_members(actor)
        except Rejected: return denied()
        row=Notification.objects.filter(pk=pk,member_id=actor).first()
        if row is None: return denied()
        from .notifications import notice_destination
        destination,_=notice_destination(row.kind,row.object_id)
        mark_read(actor,pk)
    # Destination GET independently checks authorization; no business action.
    return redirect(destination)
