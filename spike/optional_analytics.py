"""Failure-isolated optional summaries, after critical automation."""
from datetime import timedelta
from django.db import connection,transaction
from .models import WorkerHeartbeat

TASKS={'map':7412216,'week':7412217}
ERROR_NAMES=tuple('analytics-'+key+'-error' for key in TASKS)
RETRY=timedelta(minutes=1)

@transaction.atomic
def refresh_optional(key,now,refresh):
    lock=TASKS[key]
    name='analytics-'+key+'-error'
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_xact_lock(%s)',[lock])
        if not cur.fetchone()[0]: return False
    if WorkerHeartbeat.objects.filter(name=name,last_tick__gt=now-RETRY).exists():
        return False
    # Roll back the optional calculation, including any partial snapshot,
    # before recording a generic persistent failure marker.
    try:
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '2s'")
                cur.execute("SET LOCAL lock_timeout = '1s'")
            changed=refresh(now)
            # Local limits end with this wrapper transaction; no core work here.
    except Exception:
        WorkerHeartbeat.objects.update_or_create(name=name,defaults={'last_tick':now})
        return False
    WorkerHeartbeat.objects.filter(name=name).delete()
    return changed
