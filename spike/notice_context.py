"""Bounded own-account indicator. Does not read notification bodies."""
from .models import Notification,Member,Profile,Avatar

def unread_notices(request):
    from django.conf import settings
    deployment={'is_real_mvp':getattr(settings,'REAL_MVP',False)}
    user=request.user
    if not user.is_authenticated or not user.is_active: return deployment
    member=Member.objects.filter(user_id=user.pk,active=True).values_list('pk',flat=True).first()
    if member is None: return deployment
    n=len(list(Notification.objects.filter(member_id=member,read_at__isnull=True).order_by('pk').values_list('pk',flat=True)[:100]))
    name=Profile.objects.filter(member_id=member).values_list('display_name',flat=True).first() or user.first_name or user.username
    initials=''.join(word[0].upper() for word in name.split()[:2])[:2] or 'У'
    return {**deployment,'unread_notice_count':'99+' if n==100 else n,'account_display_name':name,'account_initials':initials,'account_avatar':Avatar.objects.filter(member_id=member,kind='person').exists()}
