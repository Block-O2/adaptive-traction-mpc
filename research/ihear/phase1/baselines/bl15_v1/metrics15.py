"""Shared preregistered task gates. No phase or patient pooling for quality decisions."""
import numpy as np
from collections import defaultdict,Counter
from pathlib import Path
import sys,json,csv
P=Path(__file__).resolve().parent
L=P.parent/'bl1_v1'
sys.path.insert(0,str(L))
import dataset_bl1 as d
d.S=P/'scores'
d.R=P/'runs'
PH=['OUTBOUND','HOLD','RETURN']
TOL=1e-10
QUALITY='jm mpeak fpeak j jp track trackpeak fr frpeak'.split()
def vector(t,keys=d.metrics):return np.concatenate([np.atleast_1d(t[x]) for x in keys])
def compare(s,b):
    x,y=s['TASK'],b['TASK']
    checks={}
    for level in [0,5,10]:
        bad=[]
        for k in QUALITY+['fmean']:
            val=np.atleast_1d(x[k]);ref=np.atleast_1d(y[k])
            bad.extend(k+(['_hip','_knee'][j] if len(val)>1 else '') for j in np.flatnonzero(val>ref*(1+(level if k!='fmean' else 0)/100)+TOL))
        checks['Q'+str(level)]=not bad
        checks['violations'+str(level)]=bad
    time_term=(x['time']-y['time'])*(x['fmean']+y['fmean'])/2
    mean_term=(x['fmean']-y['fmean'])*(x['time']+y['time'])/2
    assert abs(x['jf']-y['jf']-time_term-mean_term)<1e-7
    return dict(**checks,time_term=time_term,mean_term=mean_term,
      matched=all(s[k]['n']==b[k]['n'] for k in PH),gain=100*(1-x['jf']/y['jf']),
      delta=x['jf']-y['jf'],dJM=x['jm']-y['jm'],dF=x['fmean']-y['fmean'],dT=x['time']-y['time'],
      hold_delta=s['HOLD']['jf']-b['HOLD']['jf'],wait=s['HOLD']['time']-.5)
def loadold():
    cat=defaultdict(dict)
    for r in csv.DictReader((L/'dataset/stages.csv').open(encoding='utf-8-sig')):
        cat[r['run']][r['phase']]={k:json.loads(v) for k,v in r.items() if k not in ('human','phase','run')}
    return cat
def rows(path):return [json.loads(x) for x in path.read_bytes().splitlines()]
def front(group,get):
    v=np.array([vector(get(r)) for r in group])
    return [not np.any(np.all(v<=x,axis=1)&np.any(v<x,axis=1)) for x in v]
if __name__=='__main__':
    old=loadold()
    controls=rows(L/'dataset/closed.jsonl')
    q=rows(L/'dataset/action_effect.jsonl')
    assert len(q)==395 and sum(x['eligible'] for x in q)==371 and len(set(x['group'] for x in q))==59
    for h in ['D0','D1','D2']:
        b=old[h+'early']
        opt=[(compare(old[x['run']],b),x['site']+x['code']) for x in q if x['human']==h and x['eligible'] and x['family']=='native']
        for gate in ['Q0','Q5','Q10']:
            print(h,gate,sorted([(round(v['gain'],3),k) for v,k in opt if v[gate] and v['gain']>0],reverse=True)[:6])
    for k in sorted(set(x['policy'] for x in controls)):
        vals=[compare(old[x['run']],old[x['base']]) for x in controls if x['policy']==k and x['human'].startswith('D')]
        if vals and all(v['Q5'] for v in vals):print('fixed Q5',k,[round(v['gain'],3) for v in vals])
