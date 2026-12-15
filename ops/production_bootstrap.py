"""Interactive first-administrator setup for an empty prepared production DB."""
import getpass
import os
import sys
import warnings

def main():
    if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.production_prepare_settings':
        raise RuntimeError('explicit offline preparation settings required')
    if len(sys.argv)!=1 or not sys.stdin.isatty() or not sys.stderr.isatty():
        raise RuntimeError('private interactive terminal required')
    import django
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from spike.production_bootstrap import initial_admin
    executor=MigrationExecutor(connection)
    executor.loader.check_consistent_history(connection)
    if executor.migration_plan(executor.loader.graph.leaf_nodes()):
        raise RuntimeError('pending migrations')
    if input('Confirm empty AM HH database; type PREPARE ADMIN: ')!='PREPARE ADMIN':
        raise RuntimeError('confirmation missing')
    name=input('Name: ')
    username=input('Login: ')
    with warnings.catch_warnings():
        warnings.simplefilter('error',getpass.GetPassWarning)
        password=getpass.getpass('Password: ')
        confirmation=getpass.getpass('Repeat password: ')
    initial_admin(name,username,password,confirmation)
    print('INITIAL_ADMIN_CREATED; web admission remains disabled')
    connection.close()

if __name__=='__main__':
    try: main()
    except Exception:
        print('INITIAL_ADMIN_REFUSED; verify empty database, permissions and password',file=sys.stderr)
        sys.exit(1)
