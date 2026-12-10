from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .views import actor_id,denied
from .services import Rejected
from . import recruitment

def integer(value,minimum=0):
    if not isinstance(value,str) or not value.isascii() or not value.isdecimal() or len(value)>19: raise Rejected('invalid id')
    n=int(value)
    if not minimum<=n<=9223372036854775807: raise Rejected('invalid id')
    return n

@never_cache
@csrf_protect
@require_http_methods(['GET','POST'])
def invite(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        if request.method=='POST':
            raw=request.POST.get('vacancy','').split(':')
            if len(raw)!=2: raise Rejected('invalid selection')
            recruitment.invite(actor,pk,integer(raw[0],1),integer(raw[1]))
            return redirect('hiring_invitations')
        person,rows=recruitment.invitation_options(actor,pk)
    except Rejected: return denied()
    return render(request,'spike/candidate_invite.html',{'person':person,'vacancies':rows})

@never_cache
@require_GET
def invitations(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: rows,pager=recruitment.page(actor,request.GET.get('page',1))
    except Rejected: return denied()
    return render(request,'spike/hiring_invitations.html',{'rows':rows,'pager':pager})

@never_cache
@csrf_protect
@require_POST
def decision(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: recruitment.decide(actor,pk,request.POST.get('action'))
    except Rejected: return denied()
    return redirect('hiring_invitations')

@never_cache
@csrf_protect
@require_POST
def stage(request,pk):
    actor=actor_id(request)
    if actor is None: return denied()
    try: listing=recruitment.set_stage(actor,pk,request.POST.get('expected'),request.POST.get('stage'),integer(request.POST.get('content_revision')))
    except Rejected: return denied()
    return redirect(reverse('workspace')+f'?domain=work&vacancy={listing}#incoming')
