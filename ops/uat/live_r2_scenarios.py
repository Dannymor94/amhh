import django,json,sys
from datetime import timedelta
from uuid import uuid4
django.setup()
from django.db import transaction
from django.contrib.auth import authenticate
from django.urls import reverse
from django.utils import timezone
from spike.models import Member
from spike.learning import create,change
from spike.rules import rules
from spike.community import propose
from spike.account import publish
from spike.services import apply,accept
from spike.negotiation import send as early_send
from spike.conversations import send as later_send
from spike import resume
creds=json.load(open(sys.argv[1],encoding='utf-8'))
password=creds['password']
roles=('demo_admin','demo_specialist','demo_employer','demo_teacher',*[f'demo_learner_{i}' for i in range(1,6)])
with transaction.atomic():
    actors={}
    for name in roles:
        user=authenticate(username=name,password=password)
        if user is None: raise SystemExit('Демо-пароль не подходит для '+name+'. Используйте --fresh для отдельной чистой базы.')
        actors[name]=Member.objects.get(user=user,active=True).pk
    specialist=actors['demo_specialist']; teacher=actors['demo_teacher']; employer=actors['demo_employer']
    tag=' (UAT '+sys.argv[3][:6]+')'
    today=timezone.localdate(); minimum=max(2,rules().group_min)
    group=create(teacher,'Практикум Python'+tag,'Синтетический сценарий набора группы.',max(6,minimum),today,today+timedelta(days=14),'18:00 UTC','Python')
    # Leave at least one place below readiness; default 4/5. No rule changes.
    for i in range(1,min(4,minimum-1)+1):
        change(actors[f'demo_learner_{i}'],group.pk,group.revision,'join');group.refresh_from_db()
    idea=propose(teacher,'Улучшить интерфейс'+tag,'Открытая синтетическая инициатива для голосования.')
    listing=publish(employer,{'kind':'work','intent':'hire','format':'remote','title':'Обсуждение отклика'+tag,'description':'Демонстрационная вакансия, не реальная работа.','capacity':1})
    app=apply(listing.pk,specialist,'Синтетический отклик')
    early_send(employer,app.pk,uuid4(),'Добрый день! Можем обсудить условия?')
    later_listing=publish(employer,{'kind':'freelance','intent':'seek_service','format':'remote','title':'Договорённость'+tag,'description':'Синтетическое сотрудничество.','capacity':1})
    later_app=apply(later_listing.pk,specialist,'Синтетический отклик')
    agreement=accept(later_app.pk,employer)
    later_send(agreement.pk,employer,uuid4(),'Демонстрационное сообщение по договорённости.')
    state=resume.load(specialist)
    if not state['revision']:
        _,_,_,result=resume.save_step(specialist,1,0,state['profile_revision'],{'headline':'Демонстрационный специалист','work_format':'remote','summary':'Синтетический черновик'},'next')
        if result!='2': raise RuntimeError('Не удалось создать черновик резюме')
    manifest={'group':reverse('learning_detail',args=[group.pk]),'group_title':group.title,'minimum':minimum,'occupied':min(4,minimum-1),'idea_title':idea.title,'early':reverse('application_chat',args=[app.pk]),'later':reverse('thread',args=[agreement.pk]),'resume':reverse('resume_builder')}
with open(sys.argv[2],'w',encoding='utf-8') as f: json.dump(manifest,f,ensure_ascii=False,indent=2)
print('UAT_SCENARIOS_PASS group/initiative/early/later/resume')
