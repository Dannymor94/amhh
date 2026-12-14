"""Offline integrity/catalog verification for a transferred synthetic staging backup."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

NAME=re.compile(r'amhh-stage-[0-9]{8}T[0-9]{6}Z-([a-f0-9]{16})\.dump')
MAX_BYTES=256*1024*1024

def verify(path,expected,*,name_pattern=NAME):
    path=Path(path)
    name=name_pattern.fullmatch(path.name)
    if not path.is_absolute() or not name or not re.fullmatch(r'[a-f0-9]{64}',expected) or name[1]!=expected[:16]:
        raise ValueError('invalid backup identity')
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700:
        raise ValueError('private directory required')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_uid!=os.geteuid() or stat.S_IMODE(before.st_mode)!=0o600 or before.st_nlink!=1 or not 0<before.st_size<=MAX_BYTES:
            raise ValueError('invalid backup file')
        digest=hashlib.file_digest(stream,'sha256').hexdigest()
        if not hmac.compare_digest(digest,expected): raise ValueError('checksum mismatch')
        stream.seek(0)
        # No connection options; pg_restore --list reads only the archive from stdin.
        env={k:v for k,v in os.environ.items() if not k.startswith('PG')}
        subprocess.run(['pg_restore','--list'],stdin=stream,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env,check=True,timeout=30)
        after=os.fstat(stream.fileno())
        if (before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_size,after.st_mtime_ns,after.st_ctime_ns):
            raise ValueError('backup changed during verification')
        return {'file':path.name,'sha256':digest,'bytes':before.st_size,'catalog_verified':True}

def main():
    try:
        if len(sys.argv)!=3: raise ValueError('invalid arguments')
        print(json.dumps(verify(sys.argv[1],sys.argv[2]),sort_keys=True))
        return 0
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        print('AMHH_BACKUP_VERIFY_FAILED',file=sys.stderr)
        return 1

if __name__=='__main__':
    raise SystemExit(main())
