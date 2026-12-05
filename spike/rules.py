"""Versioned candidate configuration; read snapshots, no automatic policy edits."""
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from .models import AutomationRules
from .services import lock_members, Rejected

BOUNDS={'group_min':(2,100),'ticket_capacity':(1,100),'initiative_daily':(1,50),
        'ticket_daily':(1,100),'listing_days':(7,180),'reminder_days':(1,30)}

def rules():
    return AutomationRules.objects.filter(pk=1).first() or AutomationRules(pk=1)

@transaction.atomic
def get_rules(actor):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    return rules()

@transaction.atomic
def update_rules(actor,revision,data):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    if set(data)!=set(BOUNDS) or any(type(data[k]) is not int or not lo<=data[k]<=hi for k,(lo,hi) in BOUNDS.items()) or data['reminder_days']>=data['listing_days']:
        raise Rejected('invalid settings')
    row,_=AutomationRules.objects.get_or_create(pk=1)
    row=AutomationRules.objects.select_for_update().get(pk=1)
    if row.revision!=revision: raise Rejected('stale settings')
    before={key:getattr(row,key) for key in BOUNDS}
    for key,value in data.items(): setattr(row,key,value)
    row.revision+=1
    row.save(update_fields=[*BOUNDS,'revision'])
    from .admin_actions import append
    append(actor,'rules_changed',row.pk,{'revision':row.revision,'before':before,'after':dict(data)})
    return row

@transaction.atomic
def availability(actor,available,*,release=False):
    member=lock_members(actor)[actor]
    if member.role!='central_admin' or type(available) is not bool or type(release) is not bool or (available and release): raise Rejected('not authorized')
    member.support_until=timezone.now()+timedelta(hours=8) if available else None
    member.support_release=release
    member.save(update_fields=['support_until','support_release'])
