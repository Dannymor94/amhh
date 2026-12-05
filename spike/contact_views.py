from django.shortcuts import render,redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .views import actor_id,denied
from .services import Rejected
from .contacts import profile_detail,send_request,decide,page

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def profile(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        if request.method=='POST':
            send_request(actor,pk,request.POST.get('body'))
            return redirect('contacts')
        data=profile_detail(actor,pk)
    except Rejected: return denied()
    return render(request,'spike/profile_detail.html',data)

@never_cache
@require_GET
def contacts(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=page(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/contacts.html',{'rows':rows,'pager':pager,'actor':actor})

@never_cache
@csrf_protect
@require_POST
def action(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: decide(actor,pk,request.POST.get('action'),request.POST.get('reply',''))
    except Rejected: return denied()
    return redirect('contacts')


@never_cache
@require_GET
def block_list(request):
    from .contacts import blocks
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=blocks(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/contact_blocks.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def block_action(request,kind,pk):
    from .contacts import change_block
    actor=actor_id(request)
    if actor is None: return denied()
    try: change_block(actor,kind,pk,request.POST.get('action'))
    except Rejected: return denied()
    return redirect('contact_blocks')
