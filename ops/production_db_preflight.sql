-- Execute only in an authorized DBA session, connected to the existing
-- PostgreSQL maintenance database. No DDL, secrets, other database names,
-- row contents, query text, session users or addresses in the report.
\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout = '5s';
SET LOCAL lock_timeout = '2s';
WITH wanted(name) AS (
    VALUES ('amhh_app'::name), ('amhh_migrate'::name)
), target AS (
    SELECT oid,datdba,datacl,datallowconn FROM pg_database WHERE datname='amhh'
), roles AS (
    SELECT w.name,r.oid,r.rolcanlogin,r.rolsuper,r.rolcreatedb,
           r.rolcreaterole,r.rolreplication,r.rolbypassrls,r.rolconnlimit
      FROM wanted w LEFT JOIN pg_roles r ON r.rolname=w.name
), role_checks AS (
    SELECT name,oid IS NOT NULL AS present,rolcanlogin AS login,
           CASE WHEN oid IS NOT NULL THEN
             rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
           END AS elevated,rolconnlimit AS connection_limit,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT count(*) FROM pg_auth_members m WHERE m.member=roles.oid)
           END AS member_of_count,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT count(*) FROM pg_auth_members m WHERE m.roleid=roles.oid)
           END AS granted_to_count,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT count(*) FROM pg_database d
              WHERE d.datallowconn AND NOT d.datistemplate
                AND d.datname NOT IN ('amhh','postgres')
                AND has_database_privilege(roles.oid,d.oid,'CONNECT'))
           END AS other_app_db_connect_count,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT has_database_privilege(roles.oid,t.oid,'CONNECT') FROM target t)
           END AS target_connect,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT has_database_privilege(roles.oid,t.oid,'CREATE') FROM target t)
           END AS target_create,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT has_database_privilege(roles.oid,t.oid,'TEMP') FROM target t)
           END AS target_temp,
           CASE WHEN oid IS NOT NULL THEN
             (SELECT t.datdba=roles.oid FROM target t)
           END AS target_owner
      FROM roles
), capacity AS (
    SELECT current_setting('max_connections')::int AS max_connections,
           current_setting('superuser_reserved_connections')::int AS superuser_reserved,
           coalesce(current_setting('reserved_connections',true),'0')::int AS reserved,
           (SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend') AS client_connections
)
SELECT jsonb_build_object(
    'report_version',1,
    'maintenance_database',current_database()='postgres',
    'server_version_num',current_setting('server_version_num')::int,
    'postgres_17_qualified',current_setting('server_version_num')::int BETWEEN 170000 AND 179999,
    'postgres_16_qualified',current_setting('server_version_num')::int BETWEEN 160000 AND 169999,
    'target_exists',EXISTS(SELECT 1 FROM target),
    'target_allows_connections',(SELECT datallowconn FROM target),
    'target_public_connect',(SELECT EXISTS(
        SELECT 1 FROM aclexplode(coalesce(t.datacl,acldefault('d',t.datdba))) a
        WHERE a.grantee=0 AND a.privilege_type='CONNECT') FROM target t),
    'other_app_dbs_with_public_connect',(SELECT count(*) FROM pg_database d
        WHERE d.datallowconn AND NOT d.datistemplate AND d.datname NOT IN ('amhh','postgres')
        AND EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a
                   WHERE a.grantee=0 AND a.privilege_type='CONNECT')),
    'unrelated_login_roles_with_target_connect',(SELECT count(*) FROM target t CROSS JOIN pg_roles r
        WHERE r.rolcanlogin AND NOT r.rolsuper AND r.oid<>t.datdba
        AND r.rolname NOT IN ('amhh_app','amhh_migrate')
        AND has_database_privilege(r.oid,t.oid,'CONNECT')),
    'roles',(SELECT jsonb_agg(to_jsonb(role_checks) ORDER BY name) FROM role_checks),
    'capacity',(SELECT to_jsonb(capacity) FROM capacity)
) AS amhh_preflight;
ROLLBACK;
