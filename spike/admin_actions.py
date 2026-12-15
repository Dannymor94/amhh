"""Append-only through application services; no private content or raw event payload."""
from django.db import connection,transaction
from .models import AdminAction,OutboxEvent
from .services import lock_members,Rejected
from .paging import page_rows

LABELS={'finance_reviewed':'Независимо рассмотрена версия финансового отчёта','budget_proposed':'Предложен план бюджета','budget_approved':'Утверждён план бюджета','budget_rejected':'Отклонён план бюджета','budget_withdrawn':'Отозван план бюджета','ticket_auto_handoff':'Автоматическая передача при плановом отсутствии','content_appeal_reviewed':'Независимо рассмотрено ограничение модерации','ticket_handoff':'Обращение передано другому ответственному','handover_proposed':'Предложена передача полномочий','handover_accepted':'Полномочия переданы','handover_declined':'Передача отклонена','handover_cancelled':'Передача отменена','content_hidden':'Публикация или профиль скрыты','content_kept':'Жалоба на содержание рассмотрена','content_restored':'Видимость восстановлена',
    'rules_changed':'Изменение правил автоматизации',
    'registration_reviewed':'Проверен новый участник',
    'membership_approved':'Членство подтверждено',
    'membership_rejected':'Членство отклонено',
    'membership_revoked':'Членство отозвано',
    'ticket_closed':'Обращение закрыто',
    'dispute_resume':'Сотрудничество возобновлено',
    'dispute_cancel':'Сотрудничество отменено',
    'initiative_published':'Инициатива опубликована',
    'event_retry':'Повтор обработки события',
    'privacy_acknowledged':'Запрос на удаление принят к рассмотрению',
    'privacy_minimized':'Подтверждённый запрос обработан офлайн в тестовой БД',
    'finance_published':'Опубликована версия финансового отчёта',
    'initiative_review_granted':'Делегирована приёмка инициативы',
    'initiative_review_revoked':'Отозвано полномочие приёмки',
    'initiative_result_reviewed':'Зафиксирована независимая приёмка',
    'appeal_reviewed':'Апелляция рассмотрена',
}
RULE_KEYS={'group_min','ticket_capacity','initiative_daily','ticket_daily','listing_days','reminder_days'}

def append(actor,action,object_id,details=None):
    if not connection.in_atomic_block: raise RuntimeError('audit must share transaction')
    if action not in LABELS or type(actor) is not int or type(object_id) is not int or min(actor,object_id)<1:
        raise ValueError('invalid audit event')
    if action=='rules_changed':
        if not isinstance(details,dict) or set(details)!={'revision','before','after'} or type(details['revision']) is not int:
            raise ValueError('invalid rules audit')
        for side in ('before','after'):
            if not isinstance(details[side],dict) or set(details[side])!=RULE_KEYS or any(type(v) is not int for v in details[side].values()):
                raise ValueError('invalid rules audit')
    elif details not in (None,{}): raise ValueError('unexpected details')
    return AdminAction.objects.create(actor_id=actor,action=action,object_id=object_id,details=details or {})

@transaction.atomic
def history(actor,page=1):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    rows,pager=page_rows(AdminAction.objects.order_by('-pk').values('id','actor_id','action','object_id','details','created_at'),50,page)
    from .rules_views import LABELS as RULE_LABELS
    for row in rows:
        row['label']=LABELS[row['action']]
        if row['action']=='rules_changed':
            row['changes']=[{'label':RULE_LABELS[k],'before':v,'after':row['details']['after'][k]} for k,v in sorted(row['details']['before'].items()) if v!=row['details']['after'][k]]
    return rows,pager

@transaction.atomic
def failures(actor,page=1):
    if lock_members(actor)[actor].role!='central_admin': raise Rejected('not authorized')
    rows,pager=page_rows(OutboxEvent.objects.filter(status='failed').order_by('-pk').values('id','kind','error_code','attempts','token'),50,page)
    for row in rows:
        row['retryable']=row['kind']=='agreement.completed' and row['error_code'] in {'lease_expired','transient'}
        row['kind_label']='Завершение сотрудничества' if row['kind']=='agreement.completed' else 'Неподдерживаемое событие'
        row['error_label']={'lease_expired':'Истёк захват','transient':'Временная ошибка','unsupported_kind':'Неподдерживаемый тип'}.get(row['error_code'],'Другая ошибка')
        del row['kind'],row['error_code']
    return rows,pager
