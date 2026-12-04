"""Check each physical connection before Django can use it."""
from django.db.backends.postgresql.base import DatabaseWrapper as PostgreSQLWrapper
from django.core.exceptions import ImproperlyConfigured

def validate_connection(conn):
    with conn.cursor() as cur:
        cur.execute("""SELECT current_database(),current_user,session_user,
            current_setting('server_version_num')::integer,
            r.rolsuper,r.rolcreatedb,r.rolcreaterole,r.rolreplication,r.rolbypassrls,
            r.rolconnlimit,d.datdba=r.oid,
            has_database_privilege(current_user,current_database(),'CREATE'),
            has_database_privilege(current_user,current_database(),'TEMP'),
            EXISTS(SELECT 1 FROM pg_auth_members m WHERE m.member=r.oid),
            EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a
                   WHERE a.grantee=0 AND a.privilege_type='CONNECT'),
            has_schema_privilege(current_user,'public','USAGE'),
            has_schema_privilege(current_user,'public','CREATE'),
            EXISTS(SELECT 1 FROM pg_namespace n,
                    LATERAL aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) a
                   WHERE n.nspname='public' AND a.grantee=0 AND a.privilege_type IN ('CREATE','USAGE')),
            EXISTS(SELECT 1 FROM pg_database other WHERE other.datallowconn AND NOT other.datistemplate
                   AND other.datname NOT IN (current_database(),'postgres')
                   AND has_database_privilege(current_user,other.oid,'CONNECT')),
            EXISTS(SELECT 1 FROM pg_roles other WHERE other.rolcanlogin AND NOT other.rolsuper
                   AND other.oid NOT IN (r.oid,d.datdba)
                   AND has_database_privilege(other.oid,d.oid,'CONNECT'))
          FROM pg_roles r JOIN pg_database d ON d.datname=current_database() WHERE r.rolname=current_user""")
        row=cur.fetchone()
    if not row or row[:3]!=('amhh_stage','amhh_stage_app','amhh_stage_app') or not 170000<=row[3]<180000:
        raise ImproperlyConfigured('unexpected staging database, role or PostgreSQL major')
    if any(row[4:9]) or not 1<=row[9]<=8 or any(row[10:15]) or not all(row[15:17]) or any(row[17:20]):
        raise ImproperlyConfigured('shared staging database isolation policy failed')
    return {'database':row[0],'role':row[1],'server_version_num':row[3],'connection_limit':row[9]}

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
