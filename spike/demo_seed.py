"""Local-only synthetic fixture; refuses nonempty or nonlocal databases."""
import os
import re
import sys
import json
import secrets
from uuid import uuid4
from datetime import timedelta
import django
django.setup()
from django.contrib.auth import get_user_model
from django.db import connection,transaction
from django.test import Client
from django.utils import timezone
from .models import Member,Listing,Agreement,Profile,SupportTicket,InitiativeDecision
from .account import publish,save_profile
from .services import apply,accept,confirm
from .conversations import send,review
from .community import propose,vote,publish_task,report,thank,create_group,interest
from .membership import issue,register
from .worker import run_tick
from .market_auto import subscribe,set_repeat,personal_feed
from .market_contract import INTENTS
from .opportunity_map import skill_map

def guard():
    cfg=connection.settings_dict
    name=cfg['NAME']
    from django.conf import settings
    if settings.SETTINGS_MODULE=='spike.shared_stage_settings':
        if os.getenv('AMHH_SHARED_STAGE')!='synthetic-only' or name!='amhh_stage':
            raise RuntimeError('explicit isolated shared staging required')
        connection.ensure_connection() # guarded backend validates identity and privileges
        return
    is_ci=os.getenv('GITHUB_ACTIONS')=='true' and re.fullmatch(r'amhh_demo_[0-9]+_[0-9]+',name)
    if os.getenv('AMHH_DEMO')!='synthetic-only' or cfg['HOST'] not in {'localhost','127.0.0.1','::1'} or (name!='amhh_demo' and not is_ci):
        raise RuntimeError('explicit isolated local demo database required')

@transaction.atomic
def seed():
    with connection.cursor() as cur:
        cur.execute('SELECT pg_advisory_xact_lock(%s)',[7412202])
    U=get_user_model()
    if Member.objects.exists() or U.objects.exists() or Listing.objects.exists():
        raise RuntimeError('refusing nonempty demo database')
    password=secrets.token_urlsafe(24)
    accounts={}
    def member(name,unit,role='member'):
        user=U.objects.create_user(username=name,password=password)
        accounts[name]=Member.objects.create(user=user,unit=unit,role=role,active=True)
        return accounts[name]
    admin=member('demo_admin',1,'central_admin')
    rep=member('demo_rep',2,'unit_representative')
    employer=member('demo_employer',1)
    specialist=member('demo_specialist',2)
    teacher=member('demo_teacher',3)
    for i in range(5): member(f'demo_learner_{i+1}',3)
    for m in [specialist,teacher,*[accounts[f'demo_learner_{i+1}'] for i in range(5)]]:
        save_profile(m.pk,{'revision':0,'headline':'Демонстрационный специалист','summary':'Синтетический профиль для знакомства с AM HH.',
                          'discoverable':True,'open_to_opportunities':True,'skills':['python','обучение']})
    def listing(owner,kind,title,skills,capacity=2,**extra):
        return publish(owner.pk,{'kind':kind,'title':title,'description':'Демонстрационное предложение. Не является реальной вакансией или услугой.',
                                 'capacity':capacity,'skills':skills}|extra)
    vacancy=listing(employer,'work','Разработчик Python (демо)',['python'],format='remote',price_text='120–160 тыс. ₽ / месяц')
    listing(employer,'freelance','Создание макета (демо)',['дизайн'])
    listing(teacher,'learning','Практикум Python (демо)',['python','обучение'],8,format='course',price_text='Бесплатно',duration_text='4 занятия')
    demand=listing(specialist,'work','Ищу работу Python-разработчиком (демо)',['python'],1,intent='seek_job',format='remote')
    listing(specialist,'freelance','Предлагаю дизайн интерфейсов (демо)',['дизайн'],2,intent='offer_service',price_text='По договорённости')
    listing(teacher,'learning','Наставничество Python (демо)',['python'],2,format='mentoring')
    for i in range(5):
        listing(accounts[f'demo_learner_{i+1}'],'learning',f'Хочу освоить Python (демо {i+1})',['python'],1,intent='seek_learning',format='course')
    subscribe(specialist.pk,'hire','python','remote')
    subscribe(specialist.pk,'teach','python','course')
    set_repeat(specialist.pk,demand.pk,0,30)
    for i in range(4): listing(employer,'work',f'Учебная вакансия {i+1}',['python'])
    apply(vacancy.pk,specialist.pk)
    finished=listing(employer,'freelance','Завершённый проект (демо)',['python'],1)
    agreement=accept(apply(finished.pk,specialist.pk).pk,employer.pk)
    send(agreement.pk,employer.pk,uuid4(),'Демонстрационное сообщение.')
    confirm(agreement.pk,employer.pk,1);confirm(agreement.pk,specialist.pk,1)
    review(agreement.pk,employer.pk,5,'Демонстрационный отзыв.')
    review(agreement.pk,specialist.pk,5,'Демонстрационный ответ.')
    thank(specialist.pk,agreement.pk)
    idea=propose(specialist.pk,'Улучшить поиск (демо)','Демонстрационная инициатива.')
    vote(teacher.pk,idea.pk)
    publish_task(admin.pk,idea.pk,'Синтетическое обоснование публикации.')
    group=create_group(teacher.pk,'Учебная группа (демо)','Демонстрационный набор.')
    for i in range(5): interest(accounts[f'demo_learner_{i+1}'].pk,group.pk)
    report(specialist.pk,'technical','Демонстрационное обращение.')
    admin.support_until=timezone.now()+timedelta(hours=8)
    admin.save(update_fields=['support_until'])
    pending=register(issue(rep.pk,2),'demo_pending',password)
    run_tick()
    return {'password':password,'accounts':list(accounts)+[pending.user.username]}

def verify(path):
    with open(path,encoding='utf-8') as f: creds=json.load(f)
    password=creds['password']
    c=Client()
    for username,paths,forbidden in [
        ('demo_admin',['/','/operations/','/membership/','/support/'],[]),
        ('demo_rep',['/','/membership/'],['/operations/']),
        ('demo_employer',['/','/me/','/inbox/'],['/operations/','/membership/']),
        ('demo_specialist',['/','/map/','/community/','/me/'],['/operations/']),
        ('demo_teacher',['/','/community/'],['/operations/']),
        ('demo_pending',['/membership/status/'],['/','/me/','/operations/']),
    ]:
        assert c.login(username=username,password=password)
        for url in paths: assert c.get(url).status_code==200,(username,url)
        for url in forbidden: assert c.get(url).status_code==404,(username,url)
        c.logout()
    assert c.get('/').status_code==404
    assert Profile.objects.count()==7
    assert set(Listing.objects.values_list('intent',flat=True))==set(INTENTS)
    specialist=Member.objects.get(user__username='demo_specialist')
    assert len(personal_feed(specialist.pk)['watches'])==2
    assert any(row['group_candidate'] for row in skill_map(specialist.pk)['rows'])
    assert Agreement.objects.filter(status='completed').count()==1
    assert InitiativeDecision.objects.count()==1
    assert SupportTicket.objects.filter(assignee__isnull=False).count()==1
    print('DEMO_ROLE_SMOKE_PASS accounts=11 checked_roles=6')

if __name__=='__main__':
    guard()
    if sys.argv[1:] == ['seed']:
        # Output only to an operator-controlled local file. CI redirects to mode 600.
        print(json.dumps(seed()))
    elif len(sys.argv)==3 and sys.argv[1]=='verify':
        verify(sys.argv[2])
    else:
        raise SystemExit('usage: seed | verify credentials-file')
