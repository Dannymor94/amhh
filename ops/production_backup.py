"""Guarded production-shaped backup; real admission remains disabled in settings."""
import hashlib,json,os,re,resource,shutil,stat,subprocess,sys,tempfile
from datetime import datetime,UTC
from pathlib import Path
from .backup_verify import verify,MAX_BYTES

NAME=re.compile(r'amhh-prod-[0-9]{8}T[0-9]{6}Z-([a-f0-9]{16})\.dump')
CAP=14

def inventory(folder):
    folder=Path(folder)
    if not folder.is_absolute():
        raise ValueError('absolute private directory required')
    st=folder.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o700:
        raise ValueError('private directory required')
    files=list(folder.iterdir())
    for item in files:
        info=item.lstat()
        if (not NAME.fullmatch(item.name) or not stat.S_ISREG(info.st_mode)
                or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o600
                or info.st_nlink!=1 or not 0<info.st_size<=MAX_BYTES):
            raise ValueError('unrecognized or unsafe backup file; operator review required')
    return {'count':len(files),'cap':CAP,'can_create':len(files)<CAP}

def limit_file():
    # Bound the child output while writing, not only after pg_dump exits.
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_BYTES,MAX_BYTES))

def backup(folder):
    if os.environ.get('DJANGO_SETTINGS_MODULE')!='spike.production_settings':
        raise RuntimeError('explicit guarded runtime settings required')
    import django
    django.setup()
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    folder=Path(folder)
    connection.ensure_connection()
    with connection.cursor() as cur:
        cur.execute('SELECT pg_try_advisory_lock(7412214)')
        if not cur.fetchone()[0]: raise RuntimeError('backup already running')
    try:
        if not inventory(folder)['can_create'] or shutil.disk_usage(folder).free<MAX_BYTES:
            raise RuntimeError('backup capacity or disk space requires review')
        executor=MigrationExecutor(connection)
        executor.loader.check_consistent_history(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            raise RuntimeError('pending migrations; backup from current release required')
        cfg=connection.settings_dict
        env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
        env.update(PGHOST=cfg['HOST'],PGPORT=str(cfg['PORT']),PGDATABASE=cfg['NAME'],
                   PGUSER=cfg['USER'],PGPASSWORD=cfg['PASSWORD'],
                   PGSSLMODE=cfg['OPTIONS']['sslmode'],PGCONNECT_TIMEOUT='5',
                   PGGSSENCMODE='disable',PGOPTIONS=cfg['OPTIONS']['options'])
        if 'sslrootcert' in cfg['OPTIONS']: env['PGSSLROOTCERT']=cfg['OPTIONS']['sslrootcert']
        server_major=connection.connection.info.server_version//10000
        if server_major not in (16,17): raise RuntimeError('unqualified database major')
        for binary in ('pg_dump','pg_restore'):
            version=subprocess.check_output([binary,'--version'],env=env,text=True,timeout=5)
            if not re.search(r'\b'+str(server_major)+r'\.[0-9]+\b',version):
                print('PRODUCTION_BACKUP_CLIENT_MAJOR_MISMATCH',file=sys.stderr)
                raise RuntimeError('matching PostgreSQL client required')
        fd,temp=tempfile.mkstemp(prefix='.amhh-prod-',suffix='.partial',dir=folder)
        path=Path(temp)
        try:
            with os.fdopen(fd,'wb') as out:
                subprocess.run(['pg_dump','--no-password','-Fc','--no-owner','--no-acl'],
                    stdout=out,stderr=subprocess.DEVNULL,env=env,check=True,timeout=600,preexec_fn=limit_file)
                out.flush()
                os.fsync(out.fileno())
            if not 0<path.stat().st_size<=MAX_BYTES: raise RuntimeError('invalid dump size')
            with path.open('rb') as src:
                subprocess.run(['pg_restore','--list'],stdin=src,stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,env=env,check=True,timeout=30)
            with path.open('rb') as src: digest=hashlib.file_digest(src,'sha256').hexdigest()
            final=folder/('amhh-prod-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')+'-'+digest[:16]+'.dump')
            os.link(path,final)  # never overwrite an existing archive
            path.unlink()
            dfd=os.open(folder,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
            try: os.fsync(dfd)
            finally: os.close(dfd)
            return verify(final,digest,name_pattern=NAME)
        finally:
            path.unlink(missing_ok=True)
    finally:
        connection.close()

def main():
    if len(sys.argv)==3 and sys.argv[1]=='inventory':
        result=inventory(sys.argv[2])
    elif len(sys.argv)==3 and sys.argv[1]=='backup':
        result=backup(sys.argv[2])
    elif len(sys.argv)==4 and sys.argv[1]=='verify':
        result=verify(sys.argv[2],sys.argv[3],name_pattern=NAME)
    else:
        raise ValueError('usage: production_backup inventory|backup DIRECTORY or verify FILE SHA256')
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRODUCTION_BACKUP_REFUSED',file=sys.stderr)
        sys.exit(1)
