from django import template
register=template.Library()
LABELS={'content_appeal':'Апелляция ограничения модерации','draft':'Черновик','content_report':'Жалоба на содержание','active':'Активно','archived':'В архиве','amending':'Согласование условий',
        'completed':'Завершено','disputed':'Открыт спор','cancelled':'Отменено',
        'open':'Открыто','closed':'Закрыто','support':'Помощь','technical':'Техническая ошибка',
        'complaint':'Жалоба','suggestion':'Предложение','dispute':'Спор','appeal':'Апелляция',
        'resume':'Возобновить сотрудничество','cancel':'Отменить договорённость'}
@register.filter
def ui_label(value):
    return LABELS.get(value,'Неизвестный статус')
