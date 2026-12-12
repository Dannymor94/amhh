from django.shortcuts import render,redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods,require_POST
from .views import actor_id,denied
from .services import Rejected
from .ui_receipts import issue
from .account import StaleProfile
from . import resume

def number(raw,maximum):
    if not isinstance(raw,str) or not raw.isascii() or not raw.isdecimal() or len(raw)>19 or not 0<=int(raw)<=maximum: raise Rejected('invalid number')
    return int(raw)

@never_cache
@csrf_protect
@sensitive_post_parameters()
@require_http_methods(['GET','POST'])
def builder(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try:
        state=resume.load(actor)
        step=number(request.GET.get('step',str(state['step'])),5)
        if step==0: return denied()
        if not state['revision'] and step!=1: return redirect('resume_builder')
        status=200
        if request.method=='POST':
            try:
                state,form,fs,result=resume.save_step(actor,step,number(request.POST.get('revision'),2**63-1),number(request.POST.get('profile_revision'),2**63-1),request.POST,request.POST.get('action'))
            except StaleProfile:
                # Do not silently overwrite a concurrently edited draft/profile.
                return render(request,'spike/resume_conflict.html',{'state':resume.load(actor)},status=409)
            if result in {'saved','published'}:
                issue(request,actor,'profile_home','draft_saved' if result=='saved' else 'resume_updated')
                return redirect('profile_home')
            if result: return redirect(reverse('resume_builder')+'?step='+result)
            status=400
        else: form,fs,_=resume.forms_for(step,state['data'])
    except Rejected: return denied()
    return render(request,'spike/resume_builder.html',{'state':state,'step':step,'titles':resume.TITLES,'heading':resume.TITLES[step-1],'form':form,'formset':fs},status=status)

@never_cache
@csrf_protect
@require_POST
def discard(request):
    actor=actor_id(request)
    if actor is None: return denied()
    try: resume.discard(actor,number(request.POST.get('revision'),2**63-1))
    except Rejected: return denied()
    return redirect('resume_builder')
