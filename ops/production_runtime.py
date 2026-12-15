"""Read-only runtime diagnostics and explicit worker entry. No migration or seed."""
import json
import os
import sys

def main():
    module=os.environ.get('DJANGO_SETTINGS_MODULE')
    offline=module=='spike.production_prepare_settings'
    if module!='spike.production_settings' and not offline:
        raise RuntimeError('explicit production settings required')
    if len(sys.argv)!=2 or sys.argv[1] not in {'check','status','worker'}:
        raise RuntimeError('usage: python -m ops.production_runtime check|status|worker')
    if offline and sys.argv[1]!='check': raise RuntimeError('offline preparation allows check only')
    import django
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from spike.production_backend.base import validate_connection
    from django.core.management import call_command
    connection.ensure_connection()
    metadata=validate_connection(connection.connection)
    executor=MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        raise RuntimeError('pending migrations')
    from django.conf import settings
    if getattr(settings,'REAL_MVP',False):
        from spike.models import Member
        if not Member.objects.filter(active=True,role='central_admin',user__is_active=True).exists():
            raise RuntimeError('active initial administrator required')
    connection.close()
    if sys.argv[1]=='check':
        print(json.dumps({'database_guard':metadata,'migrations':'current'},sort_keys=True))
    elif sys.argv[1]=='status':
        from spike.worker import health
        from django.utils import timezone
        result=health(timezone.now())
        print(json.dumps(result,sort_keys=True))
        connection.close()
        return 2 if result['attention'] else 0
    else:
        call_command('automation_tick',watch=True,interval=5)
    return 0

if __name__=='__main__':
    try:
        sys.exit(main())
    except Exception:
        print('PRODUCTION_RUNTIME_CHECK_FAILED',file=sys.stderr)
        sys.exit(1)
