"""Production-shaped runtime guard, admission remains CI-only."""
from django.db.backends.postgresql.base import DatabaseWrapper as PostgreSQLWrapper
from django.core.exceptions import ImproperlyConfigured

# One metadata-only query per new connection. No privileged catalog access,
# row contents, mutation, or diagnostics containing neighboring database names.
SQL = """
SELECT current_database(),current_user,session_user,
       current_setting('server_version_num')::integer,
       r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication OR r.rolbypassrls,
       r.rolconnlimit,
       d.datdba=r.oid,
       has_database_privilege(r.oid,d.oid,'CREATE') OR has_database_privilege(r.oid,d.oid,'TEMP'),
       EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid OR m.roleid=r.oid),
       EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a
              WHERE a.grantee=0 AND a.privilege_type='CONNECT'),
       EXISTS(SELECT 1 FROM pg_database other WHERE other.datallowconn AND NOT other.datistemplate
              AND other.datname NOT IN (current_database(),'postgres')
              AND has_database_privilege(r.oid,other.oid,'CONNECT')),
       EXISTS(SELECT 1 FROM pg_roles other WHERE other.rolcanlogin AND NOT other.rolsuper
              AND other.oid NOT IN (r.oid,d.datdba) AND other.rolname<>'amhh_migrate'
              AND has_database_privilege(other.oid,d.oid,'CONNECT')),
       has_schema_privilege(r.oid,n.oid,'USAGE'),
       EXISTS(SELECT 1 FROM pg_namespace ns WHERE has_schema_privilege(r.oid,ns.oid,'CREATE')),
       EXISTS(SELECT 1 FROM aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a
              WHERE a.grantee=0 AND a.privilege_type IN ('CREATE','USAGE')),
       n.nspowner=migrator.oid,
       NOT (migrator.rolsuper OR migrator.rolcreatedb OR migrator.rolcreaterole OR migrator.rolreplication OR migrator.rolbypassrls),
       migrator.rolconnlimit,
       EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=migrator.oid OR m.roleid=migrator.oid),
       d.datdba=migrator.oid,
       EXISTS(SELECT 1 FROM pg_class c JOIN pg_namespace ns ON ns.oid=c.relnamespace
              WHERE ns.nspname='public' AND c.relname='django_migrations' AND c.relkind='r'),
       EXISTS(SELECT 1 FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind IN ('r','p','S','v','m','f')
              AND c.relowner<>migrator.oid),
       EXISTS(SELECT 1 FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind IN ('r','p')
              AND (NOT has_table_privilege(r.oid,c.oid,'SELECT')
                OR has_table_privilege(r.oid,c.oid,'TRUNCATE')
                OR has_table_privilege(r.oid,c.oid,'REFERENCES')
                OR has_table_privilege(r.oid,c.oid,'TRIGGER')
                OR CASE WHEN current_setting('server_version_num')::integer>=170000
                        THEN has_table_privilege(r.oid,c.oid,'MAINTAIN') ELSE false END
                OR (c.relname<>'django_migrations' AND NOT (
                    has_table_privilege(r.oid,c.oid,'INSERT') AND has_table_privilege(r.oid,c.oid,'UPDATE')
                    AND has_table_privilege(r.oid,c.oid,'DELETE')))
                OR (c.relname='django_migrations' AND (
                    has_table_privilege(r.oid,c.oid,'INSERT') OR has_table_privilege(r.oid,c.oid,'UPDATE')
                    OR has_table_privilege(r.oid,c.oid,'DELETE'))))),
       EXISTS(SELECT 1 FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind='S'
              AND (NOT has_sequence_privilege(r.oid,c.oid,'USAGE') OR NOT has_sequence_privilege(r.oid,c.oid,'SELECT') OR has_sequence_privilege(r.oid,c.oid,'UPDATE'))),
       migrator.rolcanlogin,
       EXISTS(SELECT 1 FROM pg_stat_activity x WHERE x.usename='amhh_migrate')
FROM pg_roles r JOIN pg_database d ON d.datname=current_database()
JOIN pg_namespace n ON n.nspname='public'
JOIN pg_roles migrator ON migrator.rolname='amhh_migrate'
WHERE r.rolname=current_user
"""

def validate_connection(conn):
    with conn.cursor() as cur:
        cur.execute(SQL)
        row=cur.fetchone()
    if not row or row[:3]!=('amhh','amhh_app','amhh_app') or not 160000<=row[3]<180000:
        raise ImproperlyConfigured('unexpected production DB, role or PostgreSQL major')
    if (row[4] or not 1<=row[5]<=8 or any(row[6:12])
            or not row[12] or any(row[13:15])
            or not all(row[15:17]) or row[17]!=1
            or any(row[18:20]) or not row[20] or any(row[21:26])):
        raise ImproperlyConfigured('production runtime database isolation policy failed')
    return {'database':row[0],'role':row[1],'server_version_num':row[3],'connection_limit':row[5]}

class DatabaseWrapper(PostgreSQLWrapper):
    def get_new_connection(self,conn_params):
        conn=super().get_new_connection(conn_params)
        try:
            validate_connection(conn)
            conn.rollback()
        except BaseException:
            conn.close()
            raise
        return conn
