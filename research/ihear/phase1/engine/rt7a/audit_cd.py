"""Re-audit every native row and receipt before downsampling. No controller imports."""
from matrix import *
from series import study
import numpy as np,inspect,sys,os
from concurrent.futures import ProcessPoolExecutor
import capture as cap
from diagnostics import host_cost
from reliability import E,physical
from continuous import snapshot
from overlay_test import extend
plan=cap.plan=extend(study())
def expected(folder,n):
    path=folder/'switches.json'
    events=read(path)['commits'] if path.exists() else []
    seq=np.ones(n,dtype=int)
    for e in events:
        assert seq[e['k']]==e['prev'] and e['new']==e['prev']+1
        seq[e['k']+1:]=e['new']
    return seq
def audit(label_name):
    label,name=label_name
    folder=Path('runs',label,name)
    if (folder/'audited.json').exists():return read(folder/'audited.json')
    cap.expected=expected
    code=inspect.getsource(cap.capture)
    check="a['validation_model_version']=='belief_1' and a['model_version']==1"
    assert code.count(check)==1
    code=code.replace(check,"a['validation_model_version']=='belief_'+str(seq[k]) and a['model_version']==seq[k]")
    code=code.replace("    assert all(a['applied'] and a['ack_ns']","    seq=expected(r,len(cmd))\n    assert all(a['applied'] and a['ack_ns']",1)
    exec(code.replace('def capture(','def capture2('),vars(cap))
    rec,parts=cap.capture2(name,label)
    r=dict(rec)
    if r.get('entered') and 'physical_sha' in r:
        n=r['task_ack']
        if r['complete']:r.update(host_cost(folder,r['task_s']))
        seq=expected(folder,n+1)
        with np.load(Path('records',label,name+'.npz')) as data:
            x=data['x'];u=data['tau'];j=plan['jobs'][name]
            r.update(stepmax=cap.mag(np.diff(u,axis=0)).max())
            true,H=physical(folder,j,np.arange(len(x)))
            m=snapshot(read(folder/'static.json')['model'])
            estimates=np.tile(m.beta,(len(x),1))
            geom=m.H
            events=read(folder/'switches.json') if (folder/'switches.json').exists() else {}
            changes=events.get('commits',[])
            du=cap.mag(np.diff(u,axis=0))
            jerk=cap.mag(np.diff(x[:,27:29],n=2,axis=0))/.005**2
            for e in changes:
                k=e['k']
                assert seq[k+1]==e['new'] and seq[k]==e['prev']
                estimates[k+1:]=e['beta'];geom=np.array(e['H'])
                e.update(du=du[k],step50=du[k-10:k+11].max(),jerk50=jerk[k-10:k+11].max(),
                    executed_steps=int(np.sum(seq[1:-1]==e['new']))*20,
                    terminal_effect=bool(np.any(seq[1:-1]==e['new'])))
            grid=E(estimates-true)
            r.update(updates=len(changes),grid_final=grid[-1],grid_avg=grid.mean(),grid_fixed=E(m.beta-true[-1]),
                     geo_final=np.linalg.norm(geom-H)*1000,first_s=changes[0]['k']*.005 if changes else None,
                     switch_step=max((e['step50'] for e in changes),default=0),switch_jerk=max((e['jerk50'] for e in changes),default=0),
                     switch_cpu_ms=max((e['cpu_ns']*1e-6 for e in changes),default=0),
                     changed_frames=int(sum(seq[1:-1]>1)))
            if 'change' in j:
                start=round(sum(j['change'][:2])/.005)
                r.update(post_track=cap.rms(np.rad2deg(x[start:-1,25:27]-data['ref'][start:-1])),
                  post_JF=sum(cap.mag(x[start:-1,31:34]))*.005,post_JM=sum(cap.mag(x[start:-1,34:37]))*.005)
            r.update(cmd_effective=bool(np.any(seq[1:-1]>1)))
        if label=='B2' and (Path('../iHEAR-HI3-C3-AB/runs/B2')/name/'physical.npy').exists():
            r['repeat_equal']=r['physical_sha']==digest(Path('../iHEAR-HI3-C3-AB/runs/B2')/name/'physical.npy')
        if (folder/'latency.csv').exists() and r['complete']:
            q=cap.rows(folder/'latency.csv')[:-1]
            r['wall_over5_pct']=100*np.mean([int(a['frame_end_ns'])-int(a['begin_ns'])>5000000 for a in q])
        v=read(folder/'tap.json')
        if label=='Dextra':
            test=read(folder/'overlay.json')
            with np.load(folder/'shadow/stream.npz') as z:sent=z['samples'][:,21:]
            with np.load(Path('records',label,name+'.npz')) as z:unmodified=z['sensed']
            i=test['start']
            unmodified[i:i+test['n'],::2]+=test['delta']
            np.testing.assert_array_equal(sent,unmodified)
        assert not v['error'] and not v['exit']
        assert v['sent']==n+1 or not rec['complete']
    else:changes=[]
    vals=dict(row=r,parts=parts,changes=changes)
    import json
    raw=json.dumps(vals,default=lambda x:x.item() if isinstance(x,np.generic) else x.tolist(),allow_nan=False)
    if rec['complete'] or not r['entered']:(folder/'audited.json').write_text(raw)
    print(label,name,r.get('verified_goal'),round(r.get('jerk5',0),3),r.get('updates'),r.get('reason','')[:70],flush=True)
    return json.loads(raw)
if __name__=='__main__':
    label,*names=sys.argv[1:]
    Path('records',label).mkdir(exist_ok=True)
    names=names or [k for k in plan['jobs'] if Path('runs',label,k,'exit').exists()]
    with ProcessPoolExecutor(4) as p:res=list(p.map(audit,[(label,k) for k in names]))
    for key,rows in [('runs',[x['row'] for x in res]),('phases',[v for x in res for v in x['parts']]),('switches',[dict(run=x['row']['run'],**v) for x in res for v in x['changes']])]:
        if rows:csvsave('tables/'+label+'_'+key+'.csv',rows)
