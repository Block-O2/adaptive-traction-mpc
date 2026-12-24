"""Incremental scoring. The frozen reducer is unmodified. Invoke from bl1_v1."""
import sys, os, json, time, traceback, hashlib, gc
from pathlib import Path
P=Path(__file__).resolve().parent
B=P.parent/'bl0_v1'
os.environ['BL0_HOME']=str(P)
sys.path.insert(0,str(B))
import reduce as r
import numpy as np
from common import read, sha
S=P/'scores'
R=P/'runs'

def lattice(obs,target):
    """Reconstruct pre-dedup lattice from the actual B internal terminal target."""
    q=np.array(obs['estimated_q_dq'][:2])
    rem=np.array(target)-q
    pool=obs['candidates']
    log=[]
    if obs['phase']=='HOLD':return []
    seen=set()
    for scale in [.5,1.]:
        for direction in [(1,.5),(1,.75),(1,1),(.75,1),(.5,1)]:
            raw=np.sign(rem)*np.radians([115,110])*.2*scale*direction
            actual=np.sign(rem)*np.minimum(np.abs(rem),np.abs(raw))
            if np.all(np.abs(actual)<=1e-12):actual=rem.copy()
            hits=[a['label'] for a in pool if np.allclose(a['delta'],actual,rtol=0,atol=1e-12)]
            assert len(hits)==1,(obs['index'],raw,actual,hits,rem)
            label=hits[0]
            log.append(dict(raw_rad=raw,delta_rad=actual,clip_axes=np.abs(raw)>np.abs(rem)+1e-12,
                            mapped_to=label,duplicate=label in seen))
            seen.add(label)
    assert len(seen)==len(pool)
    return log

def check(p,score,meta):
    tag=p.name
    z=np.load(p/'native/trace.npz')
    w=np.load(S/(tag+'_writes.npz'))
    ix=np.flatnonzero(z['stage']=='TASK')
    it=ix[:-1]
    t=z['time_s'][ix]
    qv=w['native_qv']
    checks=dict(terminal=bool(z['terminal_boundary_node'][ix[-1]]),
        accel=not np.any(z['acceleration_limit_violation'][it]),
        track=(z['safety_mode'][it]=='TRACK').all(),
        no_bed=not np.any(z['shank_bed_contact_evaluation_only'][ix]),
        clearance=all(np.min(z[x][it])>=0 for x in ['session_shank_clearance_m','dev_d_session_envelope_clearance_m','dev_d_measured_sleeve_gap_m']),
        receipts_trace=all(np.array_equal(w[x],z[y][it]) for x,y in [('q','reference_q_rad'),('dq','reference_dq_rad_s'),('cmd','cr12_actuator_command_nm')]),
        grid=np.allclose(w['native_time'][19::20],t[1:],rtol=0,atol=1e-9),
        native=np.isfinite(qv).all() and np.allclose(qv[19::20,:2],z['evaluation_only_human_state_rad_rad_s'][ix[1:],:2],rtol=0,atol=1e-10),
        ROM=np.all((qv[:,:2]>=0)&(qv[:,:2]<=np.radians(125))),
        speeds=np.all(abs(qv[:,8:])<=np.radians([45,75,120,120,180,234,240,240])),
        torque=np.all(abs(w['native_cmd'])<=[436,436,194,102,66,66]))
    for k,y in [('jf','physical_cuff_force_world_n'),('jm','physical_cuff_moment_world_nm')]:
        checks[k]=abs(np.sum(np.linalg.norm(z[y][it],axis=1)*np.diff(t))-score['phases']['TASK'][k])<1e-7
    decisions=score['actions']
    events=read(p/'events.json')['events']
    plans=[json.loads(x) for x in (p/'native/learning_transitions.jsonl').read_text().splitlines()]
    assert len(events)==len(decisions)==len(plans)==len(meta)
    details=[]
    for i,(e,d,plan,aux) in enumerate(zip(events,decisions,plans,meta)):
        obs=e['obs']
        sel=plan['selected_plan']
        assert obs['measured_at']<=e['source']+1e-9 and d['decision_request_time_s']==e['source']
        assert obs['source']==e['source'] and 'truth' not in json.dumps(obs)
        assert d['executed_label']==sel['label'] and plan['selected_plan_activated'] and d['plan_activated']
        intended=e['certified'] if e['gate']=='certified' else next(x for x in obs['candidates'] if x['label']==obs['greedy'])
        assert intended['label']==sel['label'] and intended['delta']==d['executed_action_delta_q_rad']==sel['proposed_delta_q_rad']
        assert intended['target']==sel['target_q_rad']
        assert abs(intended['model_cost']-sel['total_cost'])<1e-10
        assert plan['request_time_s']==e['source']
        first=d['actual_schedule_start_physics_s']
        last=decisions[i+1]['actual_schedule_start_physics_s'] if i+1<len(events) else t[-1]
        idx=np.flatnonzero((t[:-1]>=first-1e-9)&(t[:-1]<last-1e-9))
        assert len(idx)>0 and abs(.005*len(idx)-(last-first))<1e-7
        checks['deadlines']=checks.get('deadlines',True) and aux['deadline']
        details.append(dict(i=i,internal_target=aux['target'],raw_map=lattice(obs,aux['target']),
             actual=d,plan_s=sel['schedule']['duration_s'],target=sel['target_q_rad'],
             final_dq=sel['schedule']['target_dq_rad_s'],cost=sel['total_cost'],
             request_dt=e['actual']['dt'],transition_s=plan['duration_s'],schedule_start=first,
             until_next_schedule_s=last-first,positive_receipts=len(idx),native_steps=20*len(idx),
             commands_sha256=hashlib.sha256(w['cmd'][idx].tobytes()).hexdigest()))
    return dict(extra_checks=checks,events=details,verified=all(checks.values()) and score['valid'])

def score_run(p):
    meta=[]
    def peek(path):
        obj=read(path)
        if path.name=='runtime_artifacts.json':
            for d in obj['task_decisions']:
                meta.append(dict(target=d['terminal_reference_selection']['reference_target_rad'],
                    deadline=bool(d['activation_accepted_by_deadline'] and not d['deadline_miss'] and not d['stale'])))
        return obj
    # Offline observer, return the original object untouched.
    r.read=peek
    t=time.monotonic()
    result=read(p/'result.json')
    rec=dict(status=result['status'],reason=result.get('error') or result.get('abort'),verified=False)
    intervals=[e['i'] for e in read(p/'events.json')['events'] if e.get('actual',{}).get('interval_error')]
    if intervals:
        rec['interval_error']=intervals
        rec['reason']=rec.get('reason') or 'UNRANKED_INTERVAL'
    if rec['status']=='COMPLETE' and not intervals:
        if p.name.startswith('ref'):
            rec=read(S/(p.name+'.json'))
            peek(p/'native/runtime_artifacts.json')
        else:rec=r.score(p,S)
        if rec.get('valid'):rec.update(check(p,rec,meta))
    rec['audit_wall_s']=time.monotonic()-t
    target=S/(p.name+'.audit.json')
    assert not target.exists()
    tmp=S/(p.name+'.partial')
    r.dump(tmp,rec)
    tmp.rename(target)
    print(p.name,rec['status'],rec.get('verified'),round(rec['audit_wall_s'],2),
          [k for k,v in {**rec.get('checks',{}),**rec.get('extra_checks',{})}.items() if not v],flush=True)

def ready():
    for p in sorted(R.iterdir()):
        if (S/(p.name+'.audit.json')).exists():continue
        if not (p/'result.json').exists() or not (p/'events.json').exists():continue
        if (p/'fork.json').exists() and not (p/'joined.json').exists():continue
        yield p

def main():
    while True:
        for p in ready():
            score_run(p)
            gc.collect()
        if not sys.argv[1:] or all((P/'logs'/(name+'.jsonl')).is_file() and '"done":' in
           (P/'logs'/(name+'.jsonl')).read_text() for name in sys.argv[1:]):
            if not list(ready()):break
        time.sleep(48)
if __name__=='__main__':main()

