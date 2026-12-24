"""Verification only. No channel to D. Six 90 ms measurement replays and four physical pushes."""
from diagnostics import *
from identifier import Identifier
import os
def unroll(s,shock):
    e=Identifier(Config());active=[]
    if shock:
        s=s.copy()
        i=shock['start']
        s[i:i+shock['count'],[23,25]]+=[shock['dFz'],shock['dMy']]
    for a in s:
        m=e.step(a[1],a[3:21],a[21:])
        active.append(np.r_[m.fit,m.H,m.beta,m.z])
    assert not e.blocked and e.errors==0
    return np.array(active),e
def curve(active,beta):
    ix=np.r_[0,np.flatnonzero(np.diff(active[:,0]))+1]
    return np.array([grid(a[5:16]-beta) for a in active[ix]])[np.searchsorted(ix,np.arange(len(active)),side='right')-1]
def score(name,tag,a,b,start,end):
    n=min(len(a),len(b));delta=a[:n]-b[:n]
    assert peak(delta[:start])<1e-8
    pos=np.flatnonzero(delta>.01)
    fault=len(pos)>0
    back=int(pos[-1])+1 if fault else -1
    if fault:back=max(end,back)
    recovered=fault and back+100<n
    return dict(run=name,pair=tag,start_s=start*DT,end_s=end*DT,until_s=(n-1)*DT,max_excess=max(delta[start:]),
                late=a[n-1],clean_late=b[n-1],at_end=a[end],before=a[start-1],
                delayed_harm_s=pos[0]*DT if fault else None,
                state='no excess' if not fault else ('recovered' if recovered else 'unrecovered'),
                recovery_after_s=(back-end)*DT if recovered else None)
def run(label):
    audit=[];control={};recovery=[]
    for name,j in plan['jobs'].items():
        if name not in ('P00','Bk') and j['group']!='stress':continue
        d=Path('runs',label,name)
        if not (d/'handoff.json').exists() or j['tap']!='on':continue
        f=d/'shadow/stream.npz'
        with np.load(f) as z:
            s=z['samples'];active=z['active']
        # Exact replay of the clean comparators and every perturbed live signal.
        if name in ('P00','Bk') or j['group']=='stress':
            a,e=unroll(s,None)
            events=read(d/'shadow/events.json')
            np.testing.assert_array_equal(active,a)
            assert [r['reason'] for r in events['decisions']]==[r['reason'] for r in e.events]
            audit.append(dict(run=name,frames=len(a),accepted=len(e.versions)-1,solves=e.solves,errors=e.errors,
                              replay='all frames and gates'))
        if name in ('P00','Bk') or j['push_N']:
            true=np.array(read(d/'evaluation.json')['beta'])
            control[name]=curve(active,true)
            if j['push_N']:
                start=round(j['start_s']/DT)
                recovery.append(score(name,j['person'],control[name],control[j['person']],start,start+round(j['width_s']/DT)))
            for spec in plan['shocks']:
                if spec['person']!=name:continue
                a,e=unroll(s,spec)
                index=spec['start']
                tag=f'shock_{name}_{index}'
                recovery.append(score(tag,name,curve(a,true),control[name],index,index+spec['count']))
                audit.append(dict(run=tag,frames=len(a),accepted=len(e.versions)-1,solves=e.solves,errors=e.errors,
                                  replay='measurement shock'))
                np.savez_compressed(Path('records',label,tag+'.npz'),active=a)
    assert len(recovery)==10 and len(audit)==18
    csvsave(T/(label+'_replay.csv'),audit)
    csvsave(T/(label+'_recovery.csv'),recovery)
    print(label,len(audit),len(recovery),[r['run'] for r in recovery if r['state']=='unrecovered'])
if __name__=='__main__':
    os.sched_setaffinity(0,{30})
    for label in sys.argv[1:]:run(label)
