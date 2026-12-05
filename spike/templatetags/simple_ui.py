"""Read-only, member-scoped presentation helpers."""
from django import template
from spike.models import Notification
register=template.Library()

@register.simple_tag(takes_context=True)
def unread_badge(context):
    request=context.get('request')
    if not request or not request.user.is_authenticated or not request.user.is_active:
        return 0
    return Notification.objects.filter(member__user_id=request.user.pk,member__active=True,read_at__isnull=True).count()
