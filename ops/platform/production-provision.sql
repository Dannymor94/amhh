-- Fresh production allocation only, after explicit DBA/owner approval.
-- Run interactively on verified local PostgreSQL 16 as postgres, -X -d postgres.
-- Use -v amhh_prepare_confirm=offline-preparation. No automatic adoption.
\set ON_ERROR_STOP on
\if :{?amhh_prepare_confirm}
SELECT :'amhh_prepare_confirm'='offline-preparation' AS approved \gset
\else
\set approved false
\endif
\if :approved
\else
DO $$ BEGIN RAISE EXCEPTION 'Explicit offline preparation authorization required'; END $$;
\endif
DO $$
BEGIN
    IF current_database()<>'postgres' OR current_user<>'postgres'
       OR current_setting('server_version_num')::int NOT BETWEEN 160000 AND 169999
       OR NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)
       OR EXISTS(SELECT 1 FROM pg_database WHERE datname='amhh')
       OR EXISTS(SELECT 1 FROM pg_roles WHERE rolname IN ('amhh_app','amhh_migrate'))
       OR EXISTS(SELECT 1 FROM pg_database d
           WHERE d.datallowconn AND NOT d.datistemplate AND d.datname<>'postgres'
             AND EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a
                        WHERE a.grantee=0 AND a.privilege_type='CONNECT'))
    THEN RAISE EXCEPTION 'Production allocation precondition failed; no adoption or neighbor changes';
    END IF;
END $$;
-- Roles have no login until explicit maintenance/runtime steps.
-- Partial allocation requires DBA review, never blindly rerun/drop.
CREATE ROLE amhh_migrate NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 1;
CREATE ROLE amhh_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 6;
CREATE DATABASE amhh OWNER postgres ALLOW_CONNECTIONS false;
REVOKE ALL ON DATABASE amhh FROM PUBLIC;
GRANT CONNECT ON DATABASE amhh TO amhh_migrate,amhh_app;
ALTER DATABASE amhh ALLOW_CONNECTIONS true;
\connect amhh
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO amhh_migrate;
GRANT USAGE ON SCHEMA public TO amhh_app;
-- Enter independent generated passwords through psql's private prompt.
\password amhh_migrate
\password amhh_app
-- Leave both roles NOLOGIN. Explicit DBA enables only migrator for maintenance,
-- then disables/drains it before enabling runtime for offline checks/bootstrap.
\echo 'OFFLINE_DB_ALLOCATED; both roles NOLOGIN; no web activation'
