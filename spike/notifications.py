"""Database-only inbox. No message bodies or external delivery."""
from django.db import transaction
from django.utils import timezone
from .models import Notification
from .services import lock_members, Rejected
from .paging import page_rows

LABELS={'new_member':'Новый участник зарегистрировался','ticket_reply':'Команда ответила на ваше обращение','application_message':'Новое сообщение по отклику','candidate_invite':'Приглашение на вакансию','candidate_invite_result':'Решение по приглашению на вакансию','group_auto_closed':'Учебная группа закрыта без автоматического подтверждения обучения','content_appeal_result':'Рассмотрена ваша апелляция модерации','ticket_assigned':'Вам передано обращение','group_started':'Учебная группа начала обучение','group_cancelled':'Набор учебной группы отменён','group_promoted':'Освободилось место в учебной группе','group_attendance':'Подтверждение участия в обучении','milestone_changed':'Изменение этапа сотрудничества','cancellation_proposed':'Предложена взаимная отмена','cancellation_decided':'Рассмотрено предложение об отмене','admin_handover':'Изменение предложения о передаче полномочий','listing_moderation':'Изменена видимость вашего объявления','profile_moderation':'Изменена видимость вашего профиля','contact_request':'Новый запрос на знакомство','contact_result':'Решение по запросу на знакомство','market_match':'Новое совпадение по подписке','market_repeat':'Проверьте повторяющуюся потребность','application_rejected':'Отклик отклонён','application_withdrawn':'Отклик отозван','application':'Новый отклик','accepted':'Отклик принят','message':'Новое сообщение','completed':'Сотрудничество завершено','listing_due':'Подтвердите актуальность объявления','dispute_open':'Открыт спор','dispute_resolved':'Модератор рассмотрел спор','initiative_review':'Назначена независимая приёмка задачи'}

def notify(member,kind,object_id,key):
    if kind not in LABELS: raise ValueError('unknown notification')
    return Notification.objects.get_or_create(member_id=member,key=key,defaults={'kind':kind,'object_id':object_id})[0]

@transaction.atomic
def inbox_page(actor,page=1):
    lock_members(actor)
    rows,pager=page_rows(Notification.objects.filter(member_id=actor).order_by('-pk').values('id','kind','object_id','read_at'),50,page)
    for item in rows:
        item['label']=LABELS[item['kind']]
        item['destination'],item['open_label']=notice_destination(item['kind'],item['object_id'])
    return {'rows':rows,'pager':pager}

def inbox(actor):
    return inbox_page(actor)['rows']

@transaction.atomic
def mark_read(actor,pk):
    lock_members(actor)
    row=Notification.objects.filter(pk=pk,member_id=actor).first()
    if row is None: raise Rejected('not found')
    Notification.objects.filter(pk=pk,member_id=actor,read_at__isnull=True).update(read_at=timezone.now())

@transaction.atomic
def mark_all_read(actor):
    lock_members(actor)
    Notification.objects.filter(member_id=actor,read_at__isnull=True).update(read_at=timezone.now())


@transaction.atomic
def mark_chat_read(actor,application_id,agreement_id,early_ids,later_ids):
    """Only acknowledge displayed, incoming messages of an authorized conversation."""
    from django.db.models import Q
    from .models import Application,ApplicationMessage,Agreement,Message
    lock_members(actor)
    app=Application.objects.filter(pk=application_id).filter(Q(member_id=actor)|Q(listing__owner_id=actor)).first()
    if app is None: raise Rejected('not found')
    if agreement_id is not None and not Agreement.objects.filter(pk=agreement_id,application_id=app.pk).exists():
        raise Rejected('not found')
    if len(early_ids)+len(later_ids)>100 or (later_ids and agreement_id is None):
        raise Rejected('invalid message selection')
    early=ApplicationMessage.objects.filter(application_id=app.pk,pk__in=early_ids).exclude(sender_id=actor).values_list('pk',flat=True)
    later=Message.objects.filter(agreement_id=agreement_id,pk__in=later_ids).exclude(sender_id=actor).values_list('pk',flat=True) if agreement_id is not None else []
    scope=Q(kind='application_message',object_id=app.pk,key__in=[f'application-message:{pk}' for pk in early])
    if agreement_id is not None:
        scope|=Q(kind='message',object_id=agreement_id,key__in=[f'message:{pk}' for pk in later])
    return Notification.objects.filter(scope,member_id=actor,read_at__isnull=True).update(read_at=timezone.now())


def notice_destination(kind,object_id):
    from django.urls import reverse
    if kind=='new_member':
        return reverse('registration_review',args=[object_id]),'Открыть участника'
    if kind=='ticket_reply':
        return reverse('support',query={'ticket':object_id}),'Открыть ответ'
    groups=[
        ({'application','application_rejected','application_withdrawn'},'application_chat','Открыть отклик',True),
        ({'application_message'},'application_chat','Открыть обсуждение отклика',True),
        ({'candidate_invite','candidate_invite_result'},'hiring_invitations','Открыть приглашения на вакансии',False),
        ({'market_match'},'listing_detail','Открыть публикацию',True),
        ({'group_auto_closed','group_promoted','group_attendance','group_started','group_cancelled'},'learning_detail','Открыть учебную группу',True),
        ({'content_appeal_result'},'content_appeals','Открыть решения',False),
        ({'ticket_assigned'},'support','Открыть обращения',False),
        ({'admin_handover'},'admin_handover','Открыть предложение',False),
        ({'listing_moderation'},'listing_detail','Открыть своё объявление',True),
        ({'profile_moderation'},'profile_detail','Открыть свой профиль',True),
        ({'contact_request','contact_result'},'contacts','Открыть знакомства',False),
        ({'initiative_review'},'initiative_review','Открыть задачу для проверки',True),
        ({'market_repeat','listing_due'},'my_publications','Мои объявления',False),
        ({'cancellation_proposed','cancellation_decided','milestone_changed','accepted','message','completed','dispute_open','dispute_resolved'},'thread','Открыть договорённость',True),
    ]
    for kinds,route,label,has_pk in groups:
        if kind in kinds:
            return reverse(route,args=[object_id] if has_pk else []),label
    return reverse('inbox'),'К уведомлениям'
