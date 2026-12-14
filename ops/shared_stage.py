"""Explicit staging maintenance; never creates, drops or restores a database."""
import os,sys,json,subprocess,tempfile,hashlib,stat,re,shutil,resource
from pathlib import Path
from datetime import datetime,UTC

def main():
    if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.shared_stage_settings':
        raise RuntimeError('explicit shared staging settings required')
    import django
    django.setup()
    from django.db import connection
    from django.core.management import call_command
    from spike.shared_backend.base import validate_connection
    if len(sys.argv)<2 or sys.argv[1] not in {'check','migrate','backup'}:
        raise RuntimeError('usage: python -m ops.shared_stage check|migrate|backup DIRECTORY')
    action=sys.argv[1]
    if len(sys.argv)!=(3 if action=='backup' else 2):
        raise RuntimeError('invalid argument count')
    connection.ensure_connection()
    data=validate_connection(connection.connection)
    if action=='check':
        print(json.dumps(data,sort_keys=True))
    elif action=='migrate':
        # Session advisory lock serializes cooperating migration commands.
        with connection.cursor() as cur:
            cur.execute('SELECT pg_try_advisory_lock(7412211)')
            if not cur.fetchone()[0]:raise RuntimeError('another migration is running')
        try: call_command('migrate',interactive=False)
        finally:
            with connection.cursor() as cur:cur.execute('SELECT pg_advisory_unlock(7412211)')
    else:
        folder=Path(sys.argv[2])
        if not folder.is_absolute() or not folder.is_dir() or folder.is_symlink():
            raise RuntimeError('existing private absolute backup directory required')
        st=folder.stat()
        if st.st_uid!=os.getuid() or stat.S_IMODE(st.st_mode)!=0o700:
            raise RuntimeError('backup directory must be owned by operator with mode 0700')
        # Serialize cooperating backup commands before inventory/capacity checks.
        with connection.cursor() as cur:
            cur.execute('SELECT pg_try_advisory_lock(7412214)')
            if not cur.fetchone()[0]:raise RuntimeError('another backup is running')
        from .backup_inventory import require_capacity
        require_capacity(folder)
        if shutil.disk_usage(folder).free<256*1024*1024:
            raise RuntimeError('insufficient free backup space')
        cfg=connection.settings_dict
        # Explicit environment: ignore inherited service files and PGOPTIONS.
        env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
        env.update(PGHOST=cfg['HOST'],PGPORT=str(cfg['PORT']),PGDATABASE=cfg['NAME'],
                   PGUSER=cfg['USER'],PGPASSWORD=cfg['PASSWORD'],PGSSLMODE=cfg['OPTIONS']['sslmode'],
                   PGCONNECT_TIMEOUT='5',PGGSSENCMODE='disable',PGOPTIONS=cfg['OPTIONS']['options'])
        if 'sslrootcert' in cfg['OPTIONS']:env['PGSSLROOTCERT']=cfg['OPTIONS']['sslrootcert']
        # Use the same major as the verified live database, not the runner default.
        from django.db.migrations.executor import MigrationExecutor
        executor=MigrationExecutor(connection)
        executor.loader.check_consistent_history(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()): raise RuntimeError('pending migrations')
        major=data['server_version_num']//10000
        if os.getenv('AMHH_PLATFORM_STAGE')=='synthetic-only':
            for binary in ('pg_dump','pg_restore'):
                output=subprocess.check_output([binary,'--version'],env=env,text=True,timeout=5)
                if not re.search(r'\b'+str(major)+r'\.[0-9]+\b',output):
                    raise RuntimeError('matching PostgreSQL client required')
        def limit_file():
            resource.setrlimit(resource.RLIMIT_FSIZE,(256*1024*1024,256*1024*1024))
        # PostgreSQL role quota also covers the extra pg_dump connection.
        fd,tmp=tempfile.mkstemp(prefix='.amhh-stage-',suffix='.partial',dir=folder)
        path=Path(tmp)
        try:
            with os.fdopen(fd,'wb') as out:
                subprocess.run(['pg_dump','--no-password','-Fc','--no-owner','--no-acl'],
                    env=env,stdout=out,stderr=subprocess.DEVNULL,check=True,timeout=600,preexec_fn=limit_file)
                out.flush();os.fsync(out.fileno())
            if not path.stat().st_size:raise RuntimeError('empty backup')
            with path.open('rb') as src:
                subprocess.run(['pg_restore','--list'],stdin=src,env=env,stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,check=True,timeout=30)
            with path.open('rb') as src:digest=hashlib.file_digest(src,'sha256').hexdigest()
            final=folder/('amhh-stage-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')+'-'+digest[:16]+'.dump')
            os.link(path,final) # no overwrite
            dfd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(dfd)
            finally:os.close(dfd)
            print(json.dumps({'file':final.name,'sha256':digest,'bytes':path.stat().st_size}))
        finally:path.unlink(missing_ok=True)
    connection.close()

if __name__=='__main__':
    try:main()
    except Exception:
        # Never disclose secrets, raw server errors or application records.
        print('SHARED_STAGE_OPERATION_FAILED',file=sys.stderr)
        sys.exit(1)
