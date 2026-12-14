#!/usr/bin/env python3
# Standalone preflight. Read-only; no installation or service changes.
"""Standalone host check. Optional explicit local DBA read-only query."""
import argparse,json,os,platform,re,shutil,subprocess,sys
from pathlib import Path
def version(binary,args):
    if not shutil.which(binary):return None
    try:
        p=subprocess.run([binary,*args],text=True,capture_output=True,timeout=3,check=True)
        return p.stdout.splitlines()[0][:180]
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):return 'unavailable'

# Preliminary sizing only. Actual concurrent load and neighbor capacity need review.
MIN_DISK=3*1024**3
MIN_MEMORY=1024**3
PORTS=(8015,8016)
RESERVED_PATHS=('/opt/projects/amhh','/opt/projects/amhh-stage','/etc/amhh','/etc/amhh-stage',
                 '/etc/caddy/sites/amhh.caddy','/etc/caddy/sites/amhh-stage.caddy',
                 '/etc/systemd/system/amhh-web.service','/etc/systemd/system/amhh-worker.service',
                 '/etc/systemd/system/amhh-stage-web.service','/etc/systemd/system/amhh-stage-worker.service')

def port_snapshot():
    ports=set()
    try:
        for filename in ('/proc/net/tcp','/proc/net/tcp6'):
            with open(filename) as stream:
                next(stream)
                for line in stream:
                    fields=line.split()
                    if fields[3]=='0A':
                        ports.add(int(fields[1].rsplit(':',1)[1],16))
    except (OSError,ValueError,IndexError,StopIteration):
        return None
    return {str(port):port in ports for port in PORTS}

def client_major(binary):
    value=version(binary,['--version'])
    match=re.search(r'\b(\d+)\.\d+\b',value or '')
    return int(match[1]) if match else None

def host_facts(filesystem):
    memory=None
    try:
        with open('/proc/meminfo') as src:
            memory=int(next(line.split()[1] for line in src if line.startswith('MemAvailable:')))*1024
    except (OSError,StopIteration,ValueError): pass
    return {'linux_x86_64':platform.system()=='Linux' and platform.machine()=='x86_64',
            'python_313':sys.version_info[:2]==(3,13),
            'systemd_binary':shutil.which('systemctl') is not None,
            'systemd_runtime':Path('/run/systemd/system').is_dir(),
            'clients':{name:client_major(name) for name in ('psql','pg_dump','pg_restore')},
            'available_memory_bytes':memory,'free_disk_bytes':shutil.disk_usage(filesystem).free,
            'logical_cpus':os.cpu_count(),
            'listening_ports':port_snapshot(),
            'reserved_paths_present':[p for p in RESERVED_PATHS if os.path.lexists(p)]}

def integer(value):
    return type(value) is int and value>=0

def db_assessment(report):
    if report is None: return ['DBA_REPORT_MISSING'],None
    if not isinstance(report,dict) or report.get('report_version')!=1:
        return ['DBA_REPORT_INVALID'],None
    issues=[]
    major=report.get('server_version_num')
    if report.get('maintenance_database') is not True: issues.append('DBA_WRONG_MAINTENANCE_DB')
    if not integer(major) or not 160000<=major<170000 or report.get('postgres_16_qualified') is not True:
        issues.append('DB_MAJOR_UNQUALIFIED')
    if report.get('target_exists') is not False: issues.append('TARGET_EXISTS_OR_UNKNOWN_REVIEW')
    roles=report.get('roles')
    if (not isinstance(roles,list) or len(roles)!=2
        or not all(isinstance(r,dict) for r in roles)
        or {r.get('name') for r in roles if isinstance(r.get('name'),str)}!={'amhh_app','amhh_migrate'}):
        issues.append('DB_ROLE_INVENTORY_INVALID')
    elif any(r.get('present') is not False for r in roles):
        issues.append('RESERVED_ROLE_EXISTS_OR_UNKNOWN_REVIEW')
    neighbors=report.get('other_app_dbs_with_public_connect')
    if not integer(neighbors) or neighbors!=0:
        issues.append('NEIGHBOR_PUBLIC_CONNECT_REVIEW')
    capacity=report.get('capacity')
    keys=('max_connections','superuser_reserved','reserved','client_connections')
    available=None
    if isinstance(capacity,dict) and all(integer(capacity.get(k)) for k in keys):
        available=max(0,capacity['max_connections']-capacity['superuser_reserved']-capacity['reserved']-capacity['client_connections'])
    if available is None or available<7:
        issues.append('DB_CONNECTION_HEADROOM_REVIEW')
    return issues,available

def assess(host,report=None):
    findings=[]
    for key in ('linux_x86_64','python_313','systemd_binary','systemd_runtime'):
        if host.get(key) is not True: findings.append(key.upper()+'_REVIEW')
    if host.get('clients')!={'psql':16,'pg_dump':16,'pg_restore':16}:
        findings.append('PG16_CLIENTS_REVIEW')
    for key,minimum in (('available_memory_bytes',MIN_MEMORY),('free_disk_bytes',MIN_DISK)):
        if not integer(host.get(key)) or host[key]<minimum: findings.append(key.upper()+'_REVIEW')
    if host.get('listening_ports')!={'8015':False,'8016':False}: findings.append('UPSTREAM_PORT_REVIEW')
    if host.get('reserved_paths_present')!=[]: findings.append('RESERVED_PATH_OWNERSHIP_REVIEW')
    db_issues,headroom=db_assessment(report)
    findings+=db_issues
    return {'report_version':1,'host':host,'db_snapshot_connection_headroom':headroom,
            'findings':findings,'automatic_checks':'review' if findings else 'candidate',
            'manual_review_required':['host_identity','DBA_ACL_HBA_TLS','neighbor_peak_load',
                'service_and_account_ownership','proxy_ingress_and_tls','remote_backup_and_monitoring',
                'privacy_and_owner_approval','synthetic_target_acceptance'],
            'installation_authorized':False,'changes_performed':False}


# Exact read-only SQL from ops/production_db_preflight.sql, frozen at 459154bd523324ef76c11f0fa026b51d35f57082.
DB_SQL="-- Execute only in an authorized DBA session, connected to the existing\n-- PostgreSQL maintenance database. No DDL, secrets, other database names,\n-- row contents, query text, session users or addresses in the report.\n\\set ON_ERROR_STOP on\nBEGIN READ ONLY;\nSET LOCAL statement_timeout = '5s';\nSET LOCAL lock_timeout = '2s';\nWITH wanted(name) AS (\n    VALUES ('amhh_app'::name), ('amhh_migrate'::name)\n), target AS (\n    SELECT oid,datdba,datacl,datallowconn FROM pg_database WHERE datname='amhh'\n), roles AS (\n    SELECT w.name,r.oid,r.rolcanlogin,r.rolsuper,r.rolcreatedb,\n           r.rolcreaterole,r.rolreplication,r.rolbypassrls,r.rolconnlimit\n      FROM wanted w LEFT JOIN pg_roles r ON r.rolname=w.name\n), role_checks AS (\n    SELECT name,oid IS NOT NULL AS present,rolcanlogin AS login,\n           CASE WHEN oid IS NOT NULL THEN\n             rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls\n           END AS elevated,rolconnlimit AS connection_limit,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT count(*) FROM pg_auth_members m WHERE m.member=roles.oid)\n           END AS member_of_count,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT count(*) FROM pg_auth_members m WHERE m.roleid=roles.oid)\n           END AS granted_to_count,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT count(*) FROM pg_database d\n              WHERE d.datallowconn AND NOT d.datistemplate\n                AND d.datname NOT IN ('amhh','postgres')\n                AND has_database_privilege(roles.oid,d.oid,'CONNECT'))\n           END AS other_app_db_connect_count,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT has_database_privilege(roles.oid,t.oid,'CONNECT') FROM target t)\n           END AS target_connect,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT has_database_privilege(roles.oid,t.oid,'CREATE') FROM target t)\n           END AS target_create,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT has_database_privilege(roles.oid,t.oid,'TEMP') FROM target t)\n           END AS target_temp,\n           CASE WHEN oid IS NOT NULL THEN\n             (SELECT t.datdba=roles.oid FROM target t)\n           END AS target_owner\n      FROM roles\n), capacity AS (\n    SELECT current_setting('max_connections')::int AS max_connections,\n           current_setting('superuser_reserved_connections')::int AS superuser_reserved,\n           coalesce(current_setting('reserved_connections',true),'0')::int AS reserved,\n           (SELECT count(*) FROM pg_stat_activity WHERE backend_type='client backend') AS client_connections\n)\nSELECT jsonb_build_object(\n    'report_version',1,\n    'maintenance_database',current_database()='postgres',\n    'server_version_num',current_setting('server_version_num')::int,\n    'postgres_17_qualified',current_setting('server_version_num')::int BETWEEN 170000 AND 179999,\n    'postgres_16_qualified',current_setting('server_version_num')::int BETWEEN 160000 AND 169999,\n    'target_exists',EXISTS(SELECT 1 FROM target),\n    'target_allows_connections',(SELECT datallowconn FROM target),\n    'target_public_connect',(SELECT EXISTS(\n        SELECT 1 FROM aclexplode(coalesce(t.datacl,acldefault('d',t.datdba))) a\n        WHERE a.grantee=0 AND a.privilege_type='CONNECT') FROM target t),\n    'other_app_dbs_with_public_connect',(SELECT count(*) FROM pg_database d\n        WHERE d.datallowconn AND NOT d.datistemplate AND d.datname NOT IN ('amhh','postgres')\n        AND EXISTS(SELECT 1 FROM aclexplode(coalesce(d.datacl,acldefault('d',d.datdba))) a\n                   WHERE a.grantee=0 AND a.privilege_type='CONNECT')),\n    'unrelated_login_roles_with_target_connect',(SELECT count(*) FROM target t CROSS JOIN pg_roles r\n        WHERE r.rolcanlogin AND NOT r.rolsuper AND r.oid<>t.datdba\n        AND r.rolname NOT IN ('amhh_app','amhh_migrate')\n        AND has_database_privilege(r.oid,t.oid,'CONNECT')),\n    'roles',(SELECT jsonb_agg(to_jsonb(role_checks) ORDER BY name) FROM role_checks),\n    'capacity',(SELECT to_jsonb(capacity) FROM capacity)\n) AS amhh_preflight;\nROLLBACK;\n"

def local_report():
    # Explicit opt-in; use only the operator-approved local Unix socket.
    # No inherited libpq settings, passwords, user override, ~/.psqlrc or shell.
    env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
    env.update(PGCONNECT_TIMEOUT='5',PGPASSFILE='/dev/null')
    result=subprocess.run(['psql','-X','-w','-qAt','-v','ON_ERROR_STOP=1',
                           '-h','/var/run/postgresql','-p','5432','-d','postgres'],
                          input=DB_SQL,text=True,capture_output=True,env=env,timeout=15,check=True)
    if len(result.stdout)>65536: raise ValueError('report exceeds size limit')
    return json.loads(result.stdout)

def safe_db_facts(report):
    if not isinstance(report,dict): return None
    keys=('server_version_num','other_app_dbs_with_public_connect')
    return {**{k:report.get(k) if integer(report.get(k)) else None for k in keys},
            'target_exists':report.get('target_exists') if type(report.get('target_exists')) is bool else None}

def main():
    parser=argparse.ArgumentParser(description='AM HH read-only preflight; never installs or authorizes deployment.')
    parser.add_argument('filesystem',nargs='?',default='/opt')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--db-report',help='Existing authorized DBA JSON report')
    group.add_argument('--local-db',action='store_true',help='Explicit authorized local Unix socket PostgreSQL read-only query as current OS user')
    args=parser.parse_args()
    report=None
    db_state='not_requested'
    if args.db_report:
        with open(args.db_report,'rb') as src: raw=src.read(65537)
        if len(raw)>65536: raise ValueError('report exceeds size limit')
        report=json.loads(raw)
        db_state='provided_report'
    elif args.local_db:
        try:
            report=local_report()
            db_state='local_read_only_report'
        except (OSError,ValueError,subprocess.SubprocessError):
            db_state='local_query_unavailable'
    result=assess(host_facts(args.filesystem),report)
    result['database_check']=db_state
    result['database_facts']=safe_db_facts(report)
    print(json.dumps(result,sort_keys=True,indent=2))

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRODUCTION_PREFLIGHT_REFUSED',file=sys.stderr)
        sys.exit(1)
