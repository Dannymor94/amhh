"""Bounded database-only automation tick; no external effects."""
from datetime import timedelta,UTC
from django.utils import timezone
from django.db.models import Q
from .models import OutboxEvent, WorkerHeartbeat, Listing, SupportTicket, MarketSubscription,RecurringNeed,MarketSnapshot
from .outbox import claim, fail, process_db_event, reap_exhausted
from .services import archive_due

def run_tick(*, limit=50, clock=timezone.now, handler=process_db_event):
    if not 1 <= limit <= 500:
        raise ValueError('limit must be 1..500')
    # State-based catch-up, not a replay of every missed scheduler invocation.
    now = clock()
    archived = archive_due(now, limit=limit)
    from .lifecycle import remind_due
    reminded = remind_due(now,limit=limit)
    from .market_auto import scan_subscriptions,remind_repeats
    matched=scan_subscriptions(now,limit=limit)
    repeated=remind_repeats(now,limit=limit)
    exhausted = reap_exhausted(now, limit=limit)
    processed = 0
    errors = 0
    for _ in range(limit):
        task = claim(clock(), clock=clock)
        if task is None:
            break
        pk, token = task
        try:
            if handler(pk, token, clock=clock):
                processed += 1
            else:
                errors += 1
        except Exception:
            # Never persist arbitrary exception text (may contain confidential data).
            # A DB outage may also prevent recording failure; let the command fail.
            fail(pk, token, clock(), clock=clock)
            errors += 1
    from .appeals import escalate_due
    escalated=escalate_due(now,limit=limit)
    from .community import route_tickets
    routed = route_tickets(limit=limit)
    from .learning import close_due
    groups_closed=close_due(now,limit=limit)
    from .membership import prune_unused_invites
    invites_pruned=prune_unused_invites(now,limit=limit)
    WorkerHeartbeat.objects.update_or_create(name='outbox', defaults={'last_tick':clock()})
    # Optional aggregation cannot prevent this tick's critical work.
    from .opportunity_map import refresh_market_snapshot
    from .metrics import refresh as refresh_metrics
    from .optional_analytics import refresh_optional
    snapshot=refresh_optional('map',now,refresh_market_snapshot)
    refresh_optional('week',now,refresh_metrics)
    return {'invites_pruned':invites_pruned,'groups_closed':groups_closed,'archived':archived,'exhausted':exhausted,'processed':processed,'errors':errors,'routed':routed,'escalated':escalated,'reminded':reminded,'market_matches':matched,'repeat_reminders':repeated,'market_snapshot':snapshot}

def health(now, *, stale_seconds=120, backlog_limit=100, support_hours=24):
    heartbeat = WorkerHeartbeat.objects.filter(name='outbox').values_list('last_tick',flat=True).first()
    pending = OutboxEvent.objects.filter(status='pending').count()
    failed = OutboxEvent.objects.filter(status='failed').count()
    expired = OutboxEvent.objects.filter(status='processing',lease_until__lte=now).count()
    overdue = Listing.objects.filter(status='active',expires_at__lte=now).count()
    unrouted = SupportTicket.objects.filter(status='open').filter(Q(assignee__isnull=True)|Q(assignee__active=False)|~Q(assignee__role='central_admin')|Q(assignee__support_release=True)).count()
    from .ticket_handoff import capped_handoffs
    handoff_capped=SupportTicket.objects.filter(status='open').filter(capped_handoffs()).count()
    from .learning import closure_due
    groups_due=closure_due(timezone.localdate(now)).count()
    support_overdue = SupportTicket.objects.filter(status='open',created_at__lte=now-timedelta(hours=support_hours)).count()
    watch_overdue=MarketSubscription.objects.filter(member__active=True,next_scan_at__lte=now-timedelta(minutes=30)).count()
    repeat_overdue=RecurringNeed.objects.filter(listing__owner__active=True,interval_days__gt=0,next_due__lte=now-timedelta(hours=1)).count()
    snapshot_stale=not MarketSnapshot.objects.filter(pk=1,as_of__gte=now.astimezone(UTC).date()-timedelta(days=1)).exists()
    from .optional_analytics import ERROR_NAMES
    analytics_errors=WorkerHeartbeat.objects.filter(name__in=ERROR_NAMES).count()
    stale = heartbeat is None or heartbeat <= now-timedelta(seconds=stale_seconds)
    return {'pending':pending,'failed':failed,'expired':expired,'overdue':overdue,'unrouted':unrouted,'handoff_capped':handoff_capped,'groups_due':groups_due,'support_overdue':support_overdue,'watch_overdue':watch_overdue,'repeat_overdue':repeat_overdue,'snapshot_stale':snapshot_stale,'analytics_errors':analytics_errors,'stale':stale,
            'attention':stale or failed>0 or expired>0 or pending>=backlog_limit or overdue>=backlog_limit or unrouted>0 or handoff_capped>0 or groups_due>0 or support_overdue>0 or watch_overdue>0 or repeat_overdue>0 or snapshot_stale or analytics_errors>0}
