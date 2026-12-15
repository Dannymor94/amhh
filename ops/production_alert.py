"""Production-shaped monitoring. No live alert admission in this revision."""
import json,os,subprocess,sys
from .alert_probe import tick,endpoint,deliver
from .health_probe import COUNTS,FLAGS

SOURCE='amhh-production-lab'

def observe():
    try:
        if os.environ.get('DJANGO_SETTINGS_MODULE')!='spike.production_settings':
            return 'unavailable'
        result=subprocess.run([sys.executable,'-m','ops.production_runtime','status'],
                              capture_output=True,text=True,timeout=10)
        values=json.loads(result.stdout)
        if (not isinstance(values,dict) or set(values)!=COUNTS|FLAGS
                or any(type(values[k]) is not int or values[k]<0 for k in COUNTS)
                or any(type(values[k]) is not bool for k in FLAGS)):
            return 'unavailable'
        if result.returncode==0 and not values['attention']: return 'healthy'
        if result.returncode==2 and values['attention']: return 'attention'
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    return 'unavailable'

def main():
    if os.getenv('AMHH_PRODUCTION_MODE')=='real-mvp':
        # observe() runs the guarded runtime status; no native alert transport here.
        if os.getenv('DJANGO_SETTINGS_MODULE')!='spike.production_settings' or sys.argv[1:]!=['observe']:
            print('PRODUCTION_MONITOR_ADMISSION_REFUSED')
            return 1
        state=observe()
        print(json.dumps({'state':state}))
        return {'healthy':0,'attention':2,'unavailable':1}[state]
    if (os.getenv('GITHUB_ACTIONS')!='true'
            or os.getenv('AMHH_PRODUCTION_LAB')!='synthetic-only'
            or os.getenv('AMHH_PRODUCTION_MODE')!='synthetic-acceptance'
            or os.getenv('DJANGO_SETTINGS_MODULE')!='spike.production_settings'):
        print('PRODUCTION_MONITOR_ADMISSION_REFUSED')
        return 1
    # Live transport deliberately unavailable until receiver and operator
    # are approved. CI tests inject mock transport into the durable adapter.
    if sys.argv[1:]!=['observe']:
        print('PRODUCTION_MONITOR_ADMISSION_REFUSED')
        return 1
    state=observe()
    print(json.dumps({'state':state}))
    return {'healthy':0,'attention':2,'unavailable':1}[state]

if __name__=='__main__':
    sys.exit(main())
