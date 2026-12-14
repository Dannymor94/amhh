-- DBA only. Review endpoint and permission before execution. Never use against real member data.
-- Invoke interactively with verified local psql, -X -d postgres -v amhh_stage_confirm=synthetic-only.
\set ON_ERROR_STOP on
\if :{?amhh_stage_confirm}
SELECT :'amhh_stage_confirm'='synthetic-only' AS approved \gset
\else
\set approved false
\endif
\if :approved
\else
\echo 'Explicit synthetic stage authorization missing'
\quit
\endif

DO $$
BEGIN
    IF current_database()<>'postgres' OR current_user<>'postgres'
       OR current_setting('server_version_num')::int NOT BETWEEN 160000 AND 169999
       OR NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=current_user AND rolsuper)
       OR EXISTS(SELECT 1 FROM pg_database WHERE datname='amhh_stage')
       OR EXISTS(SELECT 1 FROM pg_roles WHERE rolname='amhh_stage_app')
       OR EXISTS(SELECT 1 FROM pg_database d
           WHERE d.datallowconn AND NOT d.datistemplate AND d.datname<>'postgres'
             AND EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a
                        WHERE a.grantee=0 AND a.privilege_type='CONNECT'))
    THEN RAISE EXCEPTION 'AMHH stage precondition failed; no automatic adoption or neighbor changes';
    END IF;
END $$;

-- CREATE DATABASE is not transactional. Any partial allocation requires DBA review.
CREATE ROLE amhh_stage_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 6;
CREATE DATABASE amhh_stage OWNER postgres;
REVOKE ALL ON DATABASE amhh_stage FROM PUBLIC;
GRANT CONNECT ON DATABASE amhh_stage TO amhh_stage_app;
\connect amhh_stage
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE,CREATE ON SCHEMA public TO amhh_stage_app;
-- Enter a generated unique alphanumeric password interactively; store privately in stage.env.
\password amhh_stage_app
ALTER ROLE amhh_stage_app LOGIN;
-- No data, migrations, production roles, other DB changes, or cleanup in this file.
