"""Summarize D1 ABBA paired lab results; never confuse smoke with field INP."""
import json
import math
import sys
from pathlib import Path

root=Path(sys.argv[1])
blocks={label:json.loads((root/(label+'.json')).read_text()) for label in ('A1','B1','B2','A2')}
base=blocks['A1']
assert blocks['A2']['sha']==base['sha']
assert blocks['B1']['sha']==blocks['B2']['sha']!=base['sha']
for label,b in blocks.items():
    assert b['block']==label and b['samples_per_route']==50
    for key in ('platform','python','cpu_count','postgres','fixture','middleware'):
        assert b[key]==base[key],(label,key)
    assert b['routes'].keys()==base['routes'].keys()

def stats(values):
    ordered=sorted(values)
    assert len(ordered)==100 and all(math.isfinite(x) and x>0 for x in ordered)
    return {f'p{p}':round(ordered[math.ceil(len(ordered)*p/100)-1],3) for p in (50,75,95)}

rows=[]
for route in base['routes']:
    a=stats(blocks['A1']['routes'][route]['samples_ms']+blocks['A2']['routes'][route]['samples_ms'])
    b=stats(blocks['B1']['routes'][route]['samples_ms']+blocks['B2']['routes'][route]['samples_ms'])
    delta=round(100*(b['p95']/a['p95']-1),2)
    aq=[blocks[k]['routes'][route]['queries'] for k in ('A1','A2')]
    bq=[blocks[k]['routes'][route]['queries'] for k in ('B1','B2')]
    row={'route':route,'n_per_version':100,'base_ms':a,'candidate_ms':b,
         'p95_delta_pct':delta,'base_queries':aq,'candidate_queries':bq,
         'base_bytes':blocks['A1']['routes'][route]['bytes'],
         'candidate_bytes':blocks['B1']['routes'][route]['bytes'],
         'verdict':'PASS' if delta<=10 and max(bq)<=max(aq) else 'REVIEW'}
    rows.append(row)
    print('D1_COMPARE '+json.dumps(row),flush=True)
report={'baseline_sha':base['sha'],'candidate_sha':blocks['B1']['sha'],'design':'ABBA, one CI runner, fresh synthetic fixture per block, five warmups then 50 samples per route per block',
        'metric':'in-process Django GET wall time, no browser/field INP or capacity claim',
        'threshold':'p95 <= baseline+10%; no increase in SQL count in sampled GET',
        'rows':rows,'verdict':'PASS' if all(r['verdict']=='PASS' for r in rows) else 'REVIEW'}
(root/'comparison.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print('D1_SERVER_VERDICT '+report['verdict'],flush=True)
# REVIEW is a measured outcome, not a workflow infrastructure failure.
# The separate owner admission gate requires explicit interpretation.
