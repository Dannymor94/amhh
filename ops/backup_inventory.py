"""Read-only local backup inventory. No automatic retention or deletion."""
import json
import os
from pathlib import Path
import stat
import sys
from .backup_verify import NAME,MAX_BYTES

CAP=14

def inventory(folder):
    folder=Path(folder)
    if not folder.is_absolute():
        raise ValueError('absolute private directory required')
    parent=folder.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=os.geteuid() or stat.S_IMODE(parent.st_mode)!=0o700:
        raise ValueError('private directory required')
    entries=[]
    unknown=partial=unsafe=0
    for path in folder.iterdir():
        if not NAME.fullmatch(path.name):
            if path.name.startswith('.amhh-stage-') and path.name.endswith('.partial'):
                partial+=1
            else:
                unknown+=1
            continue
        info=path.lstat()
        valid=stat.S_ISREG(info.st_mode) and info.st_uid==os.geteuid() and stat.S_IMODE(info.st_mode)==0o600 and info.st_nlink==1 and 0<info.st_size<=MAX_BYTES
        unsafe+=not valid
        entries.append({'file':path.name,'bytes':info.st_size if valid else None,'safe_metadata':bool(valid)})
    entries.sort(key=lambda e:e['file'])
    return {'archives':entries,'count':len(entries),'cap':CAP,'remaining_slots':max(0,CAP-len(entries)),
            'unsafe_archives':unsafe,'partial_files':partial,'unknown_files':unknown,
            'can_create':len(entries)<CAP and unsafe==0,'deletion_performed':False,'content_verified':False}

def require_capacity(folder):
    result=inventory(folder)
    if not result['can_create']:
        raise RuntimeError('backup retention or file safety review required')
    return result

def main():
    try:
        if len(sys.argv)!=2: raise ValueError('invalid argument count')
        print(json.dumps(inventory(sys.argv[1]),sort_keys=True))
    except (OSError,ValueError):
        print('BACKUP_INVENTORY_REFUSED',file=sys.stderr)
        return 1
    return 0

if __name__=='__main__': raise SystemExit(main())
