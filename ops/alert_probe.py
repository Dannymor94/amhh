"""Optional independent local probe + durable, at-least-once HTTPS alert delivery.
Only synthetic staging. Receiver must deduplicate Idempotency-Key.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
import uuid
from urllib.parse import urlsplit
from urllib.request import build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler,Request
import ssl
from .health_probe import probe

STATES={'healthy','attention','unavailable'}
MAX_STATE=4096

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def endpoint(value):
    p=urlsplit(value)
    if p.scheme!='https' or not p.hostname or p.username or p.password or p.fragment or any(c.isspace() for c in value) or any(c in value for c in ('\x00','\r','\n')):
        raise ValueError('invalid endpoint')
    if p.port is not None and not 1<=p.port<=65535: raise ValueError('invalid endpoint')
    return value

def deliver(url,event):
    request=Request(endpoint(url),data=json.dumps(event,separators=(',',':')).encode(),method='POST',headers={
        'Content-Type':'application/json','Idempotency-Key':event['id'],'User-Agent':'AMHH-alert/1'})
    opener=build_opener(ProxyHandler({}),HTTPSHandler(context=ssl.create_default_context()),NoRedirect())
    try:
        with opener.open(request,timeout=5) as response:
            return 200<=response.status<300
    except (OSError,ValueError):
        return False

def private_directory(path):
    path=Path(path)
    if not path.is_absolute(): raise ValueError('absolute state directory required')
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o700:
        raise ValueError('private state directory required')
    return path

def checked_fd(fd):
    info=os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1:
        raise ValueError('unsafe state file')

@contextlib.contextmanager
def locked(path):
    fd=os.open(path/'lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        checked_fd(fd)
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def validate(state,*,source='amhh-stage'):
    if not isinstance(state,dict) or set(state)!={'delivered','pending'} or state['delivered'] not in STATES:
        raise ValueError('invalid state')
    pending=state['pending']
    if pending is not None:
        if not isinstance(pending,dict) or set(pending)!={'id','source','state'} or pending['state'] not in STATES or pending['state']==state['delivered'] or pending['source']!=source:
            raise ValueError('invalid pending event')
        if not isinstance(pending['id'],str) or str(uuid.UUID(pending['id']))!=pending['id']: raise ValueError('invalid event id')
    return state

def load(path,*,source='amhh-stage'):
    try: fd=os.open(path/'state.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    except FileNotFoundError: return {'delivered':'healthy','pending':None}
    try:
        checked_fd(fd)
        data=os.read(fd,MAX_STATE+1)
        if len(data)>MAX_STATE: raise ValueError('state too large')
        return validate(json.loads(data),source=source)
    finally: os.close(fd)

def save(path,state,*,source='amhh-stage'):
    validate(state,source=source)
    fd,name=tempfile.mkstemp(prefix='.state-',dir=path)
    try:
        with os.fdopen(fd,'w') as stream:
            json.dump(state,stream,separators=(',',':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name,path/'state.json')
        dirfd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
        try: os.fsync(dirfd)
        finally: os.close(dirfd)
    finally:
        if os.path.exists(name): os.unlink(name)

def tick(path,observe,send,*,source='amhh-stage'):
    if source not in {'amhh-stage','amhh-production-lab'}: raise ValueError('invalid alert source')
    path=private_directory(path)
    with locked(path):
        state=load(path,source=source)
        observed=observe()
        if observed not in STATES: raise ValueError('invalid observation')
        if state['pending'] is None and observed!=state['delivered']:
            state['pending']={'id':str(uuid.uuid4()),'source':source,'state':observed}
            save(path,state,source=source)  # persist before any external effect
        event=state['pending']
        if event is not None:
            if not send(dict(event)): return False
            state={'delivered':event['state'],'pending':None}
            save(path,state,source=source)
        return True

def observe():
    status,_=probe()
    return {0:'healthy',1:'attention',2:'unavailable'}.get(status,'unavailable')

def main():
    try:
        if os.getenv('AMHH_ALERT_ENABLED')!='synthetic-only' or os.getenv('AMHH_SHARED_STAGE')!='synthetic-only' or os.getenv('DJANGO_SETTINGS_MODULE')!='spike.shared_stage_settings':
            raise ValueError('explicit synthetic staging opt-in required')
        url=endpoint(os.environ['AMHH_ALERT_WEBHOOK'])
        path=os.environ['AMHH_ALERT_STATE_DIR']
        result=tick(path,observe,lambda event:deliver(url,event))
    except (OSError,ValueError,TypeError,KeyError):
        result=False
    # No URL, exception, DB details, credentials, or payload logged.
    print('AMHH_ALERT_TICK_OK' if result else 'AMHH_ALERT_TICK_FAILED')
    return 0 if result else 1

if __name__=='__main__':
    raise SystemExit(main())
