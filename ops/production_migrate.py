"""Guarded maintenance, no DB creation or role changes. Synthetic acceptance only."""
import os,sys,json

def validate(conn):
    with conn.cursor() as cur:
        cur.execute("""
        SELECT current_database(),current_user,session_user,
            current_setting('server_version_num')::integer,
            m.rolsuper OR m.rolcreatedb OR m.rolcreaterole OR m.rolreplication OR m.rolbypassrls,
            m.rolconnlimit,m.rolcanlogin,n.nspowner=m.oid,
            d.datdba IN (m.oid,a.oid),a.rolcanlogin,
            a.rolsuper OR a.rolcreatedb OR a.rolcreaterole OR a.rolreplication OR a.rolbypassrls,
            a.rolconnlimit,
            EXISTS(SELECT 1 FROM pg_auth_members x WHERE x.member IN (m.oid,a.oid) OR x.roleid IN (m.oid,a.oid)),
            EXISTS(SELECT 1 FROM pg_stat_activity x WHERE x.usename='amhh_app'
                OR (x.usename='amhh_migrate' AND x.pid<>pg_backend_pid())),
            EXISTS(SELECT 1 FROM pg_database other WHERE other.datallowconn AND NOT other.datistemplate
                 AND other.datname NOT IN (current_database(),'postgres')
                 AND (has_database_privilege(m.oid,other.oid,'CONNECT') OR has_database_privilege(a.oid,other.oid,'CONNECT'))),
            EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) x
                WHERE x.grantee=0 AND x.privilege_type='CONNECT'),
            EXISTS(SELECT 1 FROM aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) x
                WHERE x.grantee=0 AND x.privilege_type IN ('CREATE','USAGE')),
            EXISTS(SELECT 1 FROM pg_roles x WHERE x.rolcanlogin AND NOT x.rolsuper
                AND x.oid NOT IN (m.oid,a.oid,d.datdba) AND has_database_privilege(x.oid,d.oid,'CONNECT')),
            EXISTS(SELECT 1 FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind IN ('r','p','S','v','m','f') AND c.relowner<>m.oid),
            has_database_privilege(a.oid,d.oid,'CREATE') OR has_database_privilege(a.oid,d.oid,'TEMP'),
            has_schema_privilege(a.oid,n.oid,'CREATE')
        FROM pg_roles m CROSS JOIN pg_roles a
        JOIN pg_database d ON d.datname=current_database()
        JOIN pg_namespace n ON n.nspname='public'
        WHERE m.rolname=current_user AND a.rolname='amhh_app'
        """)
        row=cur.fetchone()
    if (not row or row[:3]!=('amhh','amhh_migrate','amhh_migrate')
            or not 170000<=row[3]<180000 or row[4] or row[5]!=1
            or not all(row[6:8]) or any(row[8:11])
            or not 1<=row[11]<=8 or any(row[12:])):
        raise RuntimeError('maintenance isolation or runtime drain policy failed')

def main():
    if os.environ.get('DJANGO_SETTINGS_MODULE')!='spike.production_migration_settings':
        raise RuntimeError('explicit maintenance settings required')
    if len(sys.argv)!=2 or sys.argv[1] not in {'check','migrate'}:
        raise RuntimeError('usage: python -m ops.production_migrate check|migrate')
    import django
    django.setup()
    from django.db import connection,transaction
    from django.core.management import call_command
    from django.db.migrations.executor import MigrationExecutor
    connection.ensure_connection()
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(7412211)')
        if not cur.fetchone()[0]: raise RuntimeError('maintenance already running')
    try:
        validate(connection.connection)
        if sys.argv[1]=='migrate':
            call_command('migrate',interactive=False,verbosity=0)
            executor=MigrationExecutor(connection)
            executor.loader.check_consistent_history(connection)
            if executor.migration_plan(executor.loader.graph.leaf_nodes()):
                raise RuntimeError('pending migrations')
            validate(connection.connection)
            with transaction.atomic(),connection.cursor() as cur:
                cur.execute('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO amhh_app')
                cur.execute('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO amhh_app')
                cur.execute('REVOKE INSERT, UPDATE, DELETE ON django_migrations FROM amhh_app')
        print(json.dumps({'maintenance':sys.argv[1],'runtime_disabled':True,'database':'amhh'}))
    finally:
        connection.close()  # releases session lock even on failure

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRODUCTION_MAINTENANCE_REFUSED',file=sys.stderr)
        sys.exit(1)
