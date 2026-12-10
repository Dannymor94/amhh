"""Bounded own-account indicator. Does not read notification bodies."""
from .models import Notification,Member

def unread_notices(request):
    user=request.user
    if not user.is_authenticated or not user.is_active: return {}
    member=Member.objects.filter(user_id=user.pk,active=True).values_list('pk',flat=True).first()
    if member is None: return {}
    n=len(list(Notification.objects.filter(member_id=member,read_at__isnull=True).order_by('pk').values_list('pk',flat=True)[:100]))
    return {'unread_notice_count':'99+' if n==100 else n}
