"""Native web activation requires a release-bound private operator approval.
The existence of a technical approval record is not proof of legal compliance.
"""
import json,os,pwd,re,stat
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

APPROVAL=Path('/etc/amhh/admission.json')
MARKER=Path(__file__).resolve().parent.parent/'STAGED.json'
ORIGIN='https://amhh.vnedrum.ru'

def read_root_json(path,limit):
    parent=path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid!=0 or parent.st_mode&0o022:
        raise ImproperlyConfigured('unsealed approval directory')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as src:
        info=os.fstat(src.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022 or not 0<info.st_size<=limit:
            raise ImproperlyConfigured('unsealed or oversized approval record')
        raw=src.read(limit+1)
    if len(raw)>limit: raise ImproperlyConfigured('oversized approval record')
    return json.loads(raw)

def validate_records(approval,marker):
    if (not isinstance(marker,dict) or marker.get('status')!='staged-offline-preparation'
            or marker.get('activated') is not False
            or not isinstance(marker.get('revision'),str)
            or not re.fullmatch(r'[0-9a-f]{40}',marker['revision'])):
        raise ImproperlyConfigured('sealed native release required')
    if (not isinstance(approval,dict) or set(approval)!={'decision','revision','origin','policy'}
            or approval['decision']!='owner-approved-real-mvp' or approval['revision']!=marker['revision']
            or approval['origin']!=ORIGIN):
        raise ImproperlyConfigured('release-specific owner approval missing')
    from .admission_policy import validate_bundle
    validate_bundle(approval['policy'])
    return approval['policy']

def require_real_host(env):
    if (env.get('AMHH_PRODUCTION_MODE')!='real-mvp'
            or env.get('GITHUB_ACTIONS') or env.get('AMHH_PRODUCTION_LAB')
            or os.geteuid()==0 or pwd.getpwuid(os.geteuid()).pw_name!='amhh'
            or env.get('PGHOST')!='127.0.0.1' or env.get('PGPORT')!='5432'
            or env.get('AMHH_PRODUCTION_ORIGIN')!=ORIGIN):
        raise ImproperlyConfigured('real admission requires approved dedicated native host')
    try:
        return validate_records(read_root_json(APPROVAL,262144),read_root_json(MARKER,4096))
    except (OSError,ValueError,TypeError):
        raise ImproperlyConfigured('approved native admission record unavailable') from None
