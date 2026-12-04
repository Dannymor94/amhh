"""CI-only real Gunicorn/worker process restart with a preserved database session."""
import os,sys,time,json,http.client,subprocess
from pathlib import Path
from http.cookies import SimpleCookie
from urllib.parse import urlencode

def main():
    assert os.getenv('CI')=='true' and os.getenv('GITHUB_ACTIONS')=='true'
    assert os.getenv('PGHOST')=='127.0.0.1' and os.getenv('PGDATABASE')=='amhh_stage'
    assert os.getenv('DJANGO_SETTINGS_MODULE')=='spike.shared_stage_settings'
    password=json.loads(Path(sys.argv[1]).read_text())['password']
    headers={'Host':'localhost:18443','X-Forwarded-Proto':'https','X-AMHH-Proxy':os.environ['AMHH_PROXY_TOKEN']}
    cookie={}
    def request(path,body=None,authorized=True):
        conn=http.client.HTTPConnection('127.0.0.1',18081,timeout=5)
        h=dict(headers) if authorized else {'Host':'localhost:18443','X-Forwarded-Proto':'https'}
        if cookie:h['Cookie']='; '.join(k+'='+v for k,v in cookie.items())
        if body is not None:h.update({'Content-Type':'application/x-www-form-urlencoded','Origin':'https://localhost:18443'})
        try:
            conn.request('POST' if body is not None else 'GET',path,body,h)
            r=conn.getresponse();data=r.read()
            for k,v in r.getheaders():
                if k.lower()=='set-cookie':
                    jar=SimpleCookie();jar.load(v)
                    for key,m in jar.items():cookie[key]=m.value
            return r.status,data
        finally:conn.close()
    procs=[]
    def start(args,env=None):
        p=subprocess.Popen([sys.executable,*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=env)
        procs.append(p);return p
    def stop(p):
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=15)
            except subprocess.TimeoutExpired:p.kill();p.wait()
    def web(release=False):
        module='spike.release_candidate_wsgi' if release else 'spike.shared_stage_wsgi'
        env=dict(os.environ,DJANGO_SETTINGS_MODULE='spike.release_candidate_settings',AMHH_RELEASE_CANDIDATE='synthetic-only') if release else None
        p=start(['-m','gunicorn',module+':application','--bind','127.0.0.1:18081','--workers','2','--timeout','30'],env=env)
        for _ in range(50):
            if p.poll() is not None:raise AssertionError('web exited')
            try:
                if request('/login/')[0]==200:return p
            except OSError:pass
            time.sleep(.2)
        raise AssertionError('web not ready')
    def worker():
        return start(['-m','django','automation_tick','--watch','--interval','1'])
    def tick():
        import django
        django.setup()
        from django.db import connection
        from spike.models import WorkerHeartbeat
        try:return WorkerHeartbeat.objects.get(name='outbox').last_tick
        finally:connection.close()
    def wait_tick(p,before):
        for _ in range(50):
            assert p.poll() is None
            if tick()>before:return
            time.sleep(.2)
        raise AssertionError('worker did not advance')
    try:
        w=web()
        assert request('/login/',authorized=False)[0]==403
        assert request('/login/')[0]==200
        assert request('/login/',urlencode({'csrfmiddlewaretoken':cookie['csrftoken'],'username':'demo_specialist','password':password}))[0]==302
        assert request('/me/')[0]==200
        assert request('/operations/')[0]==404
        before=tick()
        a=worker();wait_tick(a,before)
        stop(a);stop(w)
        w=web()
        assert request('/me/')[0]==200
        assert 'Ищу работу Python-разработчиком'.encode() in request('/me/')[1]
        assert request('/operations/')[0]==404
        before=tick()
        a=worker();wait_tick(a,before)
        subprocess.run([sys.executable,'ops/health_probe.py'],check=True,capture_output=True,timeout=15)
        print('SHARED_RESTART_PASS web=1 worker=1 session=1 persisted_listing=1 health=1 direct_denial=1')
        stop(a);stop(w)
        env=dict(os.environ,DJANGO_SETTINGS_MODULE='spike.release_candidate_settings',AMHH_RELEASE_CANDIDATE='')
        denied=subprocess.run([sys.executable,'-c','import spike.release_candidate_wsgi'],env=env,capture_output=True,timeout=10)
        assert denied.returncode!=0
        cookie.clear()
        w=web(release=True)
        assert request('/login/',authorized=False)[0]==403
        status,body=request('/login/?role=demo_admin')
        assert status==200 and b'demo_admin' not in body
        assert request('/login/', 'x'*65537)[0]==413
        assert request('/login/',urlencode({'csrfmiddlewaretoken':cookie['csrftoken'],'username':'demo_specialist','password':password}))[0]==302
        assert request('/me/')[0]==200 and request('/operations/')[0]==404
        print('RELEASE_BOUNDARY_PASS opt_in=1 demo_chooser_disabled=1 body_limit=1 real_data_disabled=1 scoped_session=1')
    finally:
        for p in reversed(procs):stop(p)

if __name__=='__main__':main()
