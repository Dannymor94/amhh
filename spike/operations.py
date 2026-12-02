"""Read-only aggregate dashboard; no access to private content."""
from django.db import transaction
from django.utils import timezone
from .models import Member, Listing, Agreement
from .services import lock_members, Rejected
from .worker import health

@transaction.atomic
def operations_summary(actor):
    member = lock_members(actor)[actor]
    if member.role != 'central_admin':
        raise Rejected('not authorized')
    now = timezone.now()
    return {
        'active_members':Member.objects.filter(active=True).count(),
        'active_listings':Listing.objects.filter(owner__active=True,status='active',expires_at__gt=now).count(),
        'active_agreements':Agreement.objects.filter(status__in=['active','amending']).count(),
        'completed_agreements':Agreement.objects.filter(status='completed').count(),
        'disputed_agreements':Agreement.objects.filter(status='disputed').count(),
        'automation':health(now),
    }
