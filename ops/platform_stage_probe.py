"""CI-only actual platform unit argv, strict HTTPS gate, worker and persisted session."""
import os,sys,time,json,http.client,subprocess,shlex
from pathlib import Path
from http.cookies import SimpleCookie
from urllib.parse import urlencode

def main():
    assert os.getenv('CI')=='true' and os.getenv('GITHUB_ACTIONS')=='true'
    assert os.getenv('PGHOST')=='127.0.0.1' and os.getenv('PGDATABASE')=='amhh_stage'
    assert os.getenv('DJANGO_SETTINGS_MODULE')=='spike.shared_stage_settings'
    password=json.loads(Path(sys.argv[1]).read_text())['password']
    headers={'Host':'stage.example.test','X-Forwarded-Proto':'https','X-AMHH-Proxy':os.environ['AMHH_PROXY_TOKEN'],'X-AMHH-Client-IP':'192.0.2.31'}
    cookie={}
    def request(path,body=None,authorized=True):
        conn=http.client.HTTPConnection('127.0.0.1',8015,timeout=5)
        h=dict(headers) if authorized else {'Host':'stage.example.test','X-Forwarded-Proto':'https'}
        if cookie:h['Cookie']='; '.join(k+'='+v for k,v in cookie.items())
        if body is not None:h.update({'Content-Type':'application/x-www-form-urlencoded','Origin':'https://stage.example.test'})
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
    # Execute the checked-in unit's actual argv with only the installation
    # interpreter path mapped to this isolated CI environment.
    unit=Path('ops/platform/amhh-stage-web.service').read_text().splitlines()
    prefix='/opt/projects/amhh-stage/current/.venv/bin/python'
    def command(line,enabled=True):
        args=shlex.split(line.split('=',1)[1])
        env=dict(os.environ,AMHH_RELEASE_CANDIDATE='synthetic-only',AMHH_PLATFORM_STAGE='synthetic-only' if enabled else '')
        if args[0]=='/usr/bin/env':
            assert args[1]=='DJANGO_SETTINGS_MODULE=spike.platform_stage_settings'
            env['DJANGO_SETTINGS_MODULE']='spike.platform_stage_settings'
            args=args[2:]
        assert args[0]==prefix
        return args[1:],env
    pre=[line for line in unit if line.startswith('ExecStartPre=')]
    main=[line for line in unit if line.startswith('ExecStart=')]
    assert len(pre)==3 and len(main)==1
    assert 'EnvironmentFile=/etc/amhh-stage/stage.env' in unit
    assert 'User=amhh-stage' in unit and 'ProtectSystem=strict' in unit
    args,env=command(pre[-1],enabled=False)
    assert subprocess.run([sys.executable,*args],env=env,capture_output=True,timeout=10).returncode!=0
    def web():
        for line in pre:
            args,env=command(line)
            subprocess.run([sys.executable,*args],env=env,check=True,capture_output=True,timeout=30)
        args,env=command(main[0])
        assert args[:3]==['-m','gunicorn','spike.platform_stage_wsgi:application']
        assert env['DJANGO_SETTINGS_MODULE']=='spike.platform_stage_settings'
        assert args[args.index('--bind')+1]=='127.0.0.1:8015'
        p=start(args,env=env)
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
        original=headers['X-Forwarded-Proto']
        headers['X-Forwarded-Proto']='https,http'
        assert request('/login/')[0]==403
        headers['X-Forwarded-Proto']=original
        status,body=request('/login/?role=demo_admin')
        assert status==200 and b'demo_admin' not in body
        assert request('/login/', 'x'*65537)[0]==413
        assert request('/login/',urlencode({'csrfmiddlewaretoken':cookie['csrftoken'],'username':'demo_specialist','password':password}))[0]==302
        assert request('/me/')[0]==200
        assert request('/operations/')[0]==404
        import django
        django.setup()
        from django.db import transaction,connection
        from spike.role_barrier import try_role_lock
        with transaction.atomic():
            assert try_role_lock(exclusive=False)
            # Even a POST with no valid handover data cannot enter the view
            # while another request holds the shared barrier.
            assert request('/membership/handover/',urlencode({'csrfmiddlewaretoken':cookie['csrftoken']}))[0]==503
            assert request('/me/')[0]==200
        with transaction.atomic():
            assert try_role_lock(exclusive=True)
            assert request('/me/')[0]==503
        connection.close()
        assert request('/me/')[0]==200
        print('ROLE_BARRIER_PASS concurrent_request=1 exclusive_handover=1 release=1')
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
        assert request('/login/',authorized=False)[0]==403
        print('PLATFORM_STAGE_PASS opt_in=1 exact_https=1 body_limit=1 demo_disabled=1 scoped_session=1 unit_argv=1 restart=1')
    finally:
        for p in reversed(procs):stop(p)

if __name__=='__main__':main()
