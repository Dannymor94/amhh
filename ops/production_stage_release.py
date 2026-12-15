"""Stage a release in disposable acceptance only. Never activate services or touch DB."""
import hashlib,json,os,platform,pwd,re,stat,subprocess,sys,tarfile,tempfile,venv
from pathlib import Path

LOCK='requirements.release-linux-x86_64-py313.lock'
PATHS=['spike','ops',LOCK]

def private_root(path):
    path=Path(path)
    if not path.is_absolute(): raise ValueError('absolute private directory required')
    st=path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.geteuid() or stat.S_IMODE(st.st_mode)!=0o700:
        raise ValueError('private directory required')
    return path

def digest(path):
    with path.open('rb') as src: return hashlib.file_digest(src,'sha256').hexdigest()

def stage(repo,revision,wheels,root):
    ci=(os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('AMHH_PRODUCTION_LAB')=='synthetic-only')
    host=(os.getenv('AMHH_PLATFORM_STAGE')=='synthetic-only' and os.geteuid()!=0
          and pwd.getpwuid(os.geteuid()).pw_name=='amhh-stage'
          and Path(root)==Path('/opt/projects/amhh-stage/releases'))
    offline=(os.getenv('AMHH_PRODUCTION_MODE')=='offline-preparation' and not os.getenv('GITHUB_ACTIONS')
             and not os.getenv('AMHH_PRODUCTION_LAB') and os.geteuid()!=0
             and pwd.getpwuid(os.geteuid()).pw_name=='amhh'
             and Path(root)==Path('/opt/projects/amhh/releases'))
    if not (ci or host or offline): raise RuntimeError('release staging admission remains blocked')
    if sys.version_info[:2]!=(3,13) or platform.system()!='Linux' or platform.machine()!='x86_64':
        raise RuntimeError('unsupported release platform')
    if not re.fullmatch(r'[0-9a-f]{40}',revision):
        raise ValueError('exact full commit required')
    repo=Path(repo)
    wheels=Path(wheels)
    root=private_root(root)
    if (host or offline) and root.resolve()!=root: raise ValueError('canonical stage root required')
    if not repo.is_absolute() or not wheels.is_absolute() or not wheels.is_dir() or wheels.is_symlink():
        raise ValueError('absolute source and wheel directory required')
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','--verify',revision+'^{commit}'],text=True,timeout=10).strip()
    if actual!=revision: raise ValueError('commit mismatch')
    dest=root/revision
    # Reserve a never-before-used final path; venv scripts embed absolute paths.
    # An interrupted stage is left visibly incomplete, never overwritten or activated.
    dest.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryFile() as archive:
            subprocess.run(['git','-C',str(repo),'archive','--format=tar',revision,*PATHS],
                           stdout=archive,check=True,timeout=60)
            archive.seek(0)
            with tarfile.open(fileobj=archive,mode='r:') as tar:
                seen=set()
                for member in tar:
                    p=Path(member.name)
                    if (p.is_absolute() or '..' in p.parts or p.parts[0] not in PATHS
                        or member.name in seen or not (member.isfile() or member.isdir())):
                        raise ValueError('unexpected archive member')
                    seen.add(member.name)
                    tar.extract(member,path=dest,filter='data')
        lock=dest/LOCK
        if not lock.is_file(): raise ValueError('frozen lock missing')
        venv.EnvBuilder(with_pip=True,symlinks=False).create(dest/'.venv')
        py=dest/'.venv/bin/python'
        env={k:v for k,v in os.environ.items() if not k.startswith(('PIP_','PYTHON','PG','AMHH_','DJANGO_'))}
        subprocess.run([str(py),'-m','pip','--isolated','install','--no-index','--find-links',str(wheels),
                        '--only-binary=:all:','--require-hashes','-r',str(lock)],
                       cwd=dest,env=env,check=True,timeout=180)
        subprocess.run([str(py),'-m','pip','check'],cwd=dest,env=env,check=True,timeout=30)
        subprocess.run([str(py),'-m','django','test','spike.test_production_config','--settings=spike.settings','-v','1'],
                       cwd=dest,env=env,check=True,timeout=60)
        result={'revision':revision,'lock_sha256':digest(lock),'platform':'linux-x86_64-py313',
                'status':'staged-offline-preparation' if offline else 'staged-synthetic-only','activated':False}
        marker=dest/'STAGED.json'
        with marker.open('x') as out:
            json.dump(result,out,sort_keys=True)
            out.write('\n');out.flush();os.fsync(out.fileno())
        dfd=os.open(dest,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try: os.fsync(dfd)
        finally: os.close(dfd)
        return result
    except BaseException:
        print('RELEASE_INCOMPLETE_NOT_ACTIVATED',file=sys.stderr)
        raise

def main():
    if len(sys.argv)!=5: raise ValueError('usage: production_stage_release REPO COMMIT WHEELS PRIVATE_ROOT')
    print(json.dumps(stage(*sys.argv[1:]),sort_keys=True))

if __name__=='__main__':
    try: main()
    except Exception:
        print('PRODUCTION_STAGE_REFUSED',file=sys.stderr)
        sys.exit(1)
