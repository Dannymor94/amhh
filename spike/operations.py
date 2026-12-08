"""Read-only aggregate dashboard; no access to private content."""
from django.db import transaction
from django.utils import timezone
from .models import Member, Listing, Agreement, MarketSubscription, RecurringNeed, Notification, MarketSnapshot, PrivacyRequest
from .market_contract import INTENTS
from .opportunity_map import free_listings
from .services import lock_members, Rejected
from .worker import health

@transaction.atomic
def operations_summary(actor):
    member = lock_members(actor)[actor]
    if member.role != 'central_admin':
        raise Rejected('not authorized')
    now = timezone.now()
    available=free_listings(now)
    automation=health(now)
    privacy_pending=PrivacyRequest.objects.exclude(member_id=actor).filter(status__in=['requested','acknowledged']).count()
    return {
        'privacy_pending':privacy_pending,
        'active_members':Member.objects.filter(active=True).count(),
        'active_listings':Listing.objects.filter(owner__active=True,moderation_hidden=False,status='active',expires_at__gt=now).count(),
        'active_agreements':Agreement.objects.filter(status__in=['active','amending']).count(),
        'completed_agreements':Agreement.objects.filter(status='completed').count(),
        'disputed_agreements':Agreement.objects.filter(status='disputed').count(),
        'market_demand':available.filter(intent__in=[k for k,v in INTENTS.items() if v[1]=='demand']).count(),
        'market_offers':available.filter(intent__in=[k for k,v in INTENTS.items() if v[1]=='offer']).count(),
        'market_subscriptions':MarketSubscription.objects.filter(member__active=True).count(),
        'market_recurrences':RecurringNeed.objects.filter(listing__owner__active=True,interval_days__gt=0).count(),
        'market_matches':Notification.objects.filter(member__active=True,kind='market_match').count(),
        'market_snapshot_date':MarketSnapshot.objects.filter(pk=1).values_list('as_of',flat=True).first(),
        'automation':automation,
    }
