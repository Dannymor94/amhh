"""Independent, bounded read-only probe; adapter for future supervisor, no network alerts."""
import json
import os
import subprocess
import sys

COUNTS={'pending','failed','expired','overdue','unrouted','support_overdue','watch_overdue','repeat_overdue','handoff_capped','groups_due','analytics_errors'}
FLAGS={'stale','attention','snapshot_stale'}

def probe():
    try:
        selected=os.getenv('DJANGO_SETTINGS_MODULE','spike.settings')
        if selected=='spike.shared_stage_settings': settings=selected
        elif selected in {'spike.settings','spike.demo_settings'}: settings='spike.settings'
        else: raise ValueError('unknown settings')
        result=subprocess.run([sys.executable,'-m','django','automation_tick','--health-only','--settings='+settings],
                              capture_output=True,text=True,timeout=10)
        values=json.loads(result.stdout)
        if not isinstance(values,dict) or set(values)!=COUNTS|FLAGS or any(type(values[k]) is not int or values[k]<0 for k in COUNTS) or any(type(values[k]) is not bool for k in FLAGS):
            raise ValueError('invalid probe response')
        if result.returncode==0 and not values['attention']:
            return 0,{'state':'healthy',**values}
        if result.returncode==1 and values['attention']:
            return 1,{'state':'attention',**values}
    except (OSError,ValueError,subprocess.TimeoutExpired):
        pass
    # Never emit raw exception, connection details or application payloads.
    return 2,{'state':'unavailable'}

if __name__=='__main__':
    status,data=probe()
    print(json.dumps(data,sort_keys=True))
    sys.exit(status)
