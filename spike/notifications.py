"""Database-only inbox. No message bodies or external delivery."""
from django.db import transaction
from django.utils import timezone
from .models import Notification
from .services import lock_members, Rejected
from .paging import page_rows

LABELS={'application_message':'Новое сообщение по отклику','candidate_invite':'Приглашение на вакансию','candidate_invite_result':'Решение по приглашению на вакансию','group_auto_closed':'Учебная группа закрыта без автоматического подтверждения обучения','content_appeal_result':'Рассмотрена ваша апелляция модерации','ticket_assigned':'Вам передано обращение','group_started':'Учебная группа начала обучение','group_cancelled':'Набор учебной группы отменён','group_promoted':'Освободилось место в учебной группе','group_attendance':'Подтверждение участия в обучении','milestone_changed':'Изменение этапа сотрудничества','cancellation_proposed':'Предложена взаимная отмена','cancellation_decided':'Рассмотрено предложение об отмене','admin_handover':'Изменение предложения о передаче полномочий','listing_moderation':'Изменена видимость вашего объявления','profile_moderation':'Изменена видимость вашего профиля','contact_request':'Новый запрос на знакомство','contact_result':'Решение по запросу на знакомство','market_match':'Новое совпадение по подписке','market_repeat':'Проверьте повторяющуюся потребность','application_rejected':'Отклик отклонён','application_withdrawn':'Отклик отозван','application':'Новый отклик','accepted':'Отклик принят','message':'Новое сообщение','completed':'Сотрудничество завершено','listing_due':'Подтвердите актуальность объявления','dispute_open':'Открыт спор','dispute_resolved':'Модератор рассмотрел спор','initiative_review':'Назначена независимая приёмка задачи'}

def notify(member,kind,object_id,key):
    if kind not in LABELS: raise ValueError('unknown notification')
    return Notification.objects.get_or_create(member_id=member,key=key,defaults={'kind':kind,'object_id':object_id})[0]

@transaction.atomic
def inbox_page(actor,page=1):
    lock_members(actor)
    rows,pager=page_rows(Notification.objects.filter(member_id=actor).order_by('-pk').values('id','kind','object_id','read_at'),50,page)
    for item in rows: item['label']=LABELS[item['kind']]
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
