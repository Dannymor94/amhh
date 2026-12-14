"""Read-only preflight, never provisions, connects to DB, binds ports or runs services."""
import json,os,platform,re,shutil,sys
from pathlib import Path
from .host_inventory import version

# Preliminary sizing only. Actual concurrent load and neighbor capacity need review.
MIN_DISK=3*1024**3
MIN_MEMORY=1024**3
PORTS=(8013,8014)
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
    if host.get('listening_ports')!={'8013':False,'8014':False}: findings.append('UPSTREAM_PORT_REVIEW')
    if host.get('reserved_paths_present')!=[]: findings.append('RESERVED_PATH_OWNERSHIP_REVIEW')
    db_issues,headroom=db_assessment(report)
    findings+=db_issues
    return {'report_version':1,'host':host,'db_snapshot_connection_headroom':headroom,
            'findings':findings,'automatic_checks':'review' if findings else 'candidate',
            'manual_review_required':['host_identity','DBA_ACL_HBA_TLS','neighbor_peak_load',
                'service_and_account_ownership','proxy_ingress_and_tls','remote_backup_and_monitoring',
                'privacy_and_owner_approval','synthetic_target_acceptance'],
            'installation_authorized':False,'changes_performed':False}

def main():
    if len(sys.argv) not in (2,3): raise ValueError('usage: production_host_preflight FILESYSTEM [DBA_JSON]')
    report=None
    if len(sys.argv)==3:
        with open(sys.argv[2],'rb') as src:
            raw=src.read(65537)
        if len(raw)>65536: raise ValueError('report exceeds size limit')
        report=json.loads(raw)
    print(json.dumps(assess(host_facts(sys.argv[1]),report),sort_keys=True))

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRODUCTION_PREFLIGHT_REFUSED',file=sys.stderr)
        sys.exit(1)
