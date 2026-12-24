"""Bind the BAT-0 mathematical modules to the registered live handoff.
No Stage1J offline reader, historical observations, policy replay or action cache.
"""
import sys, json, time, gzip
from types import ModuleType, SimpleNamespace
from pathlib import Path
import numpy as np
from phase_coordinates import State, Phase
from native_integration import model_key
from physical_candidate import NormalPacket
from light_packet import Denied
from exact_runtime_reference import piece_time
from collections import Counter

precompiled=None

def load_math(lim, spec, sch, b, ph):
    root=precompiled.root if precompiled else Path('../BAT-0').resolve()
    v=precompiled.versions if precompiled else json.loads((root/'data/versions.json').read_text())
    assert b.sequence==351 and np.array_equal(b.beta,v['model_beta'])
    assert np.array_equal(b.state_residual_weights_nm,v['residual_weights'])
    assert np.array_equal(b.residual_limit_nm,v['model_limit'])
    for key,val in v['model_geometry'].items():
        assert np.array_equal(getattr(b.geometry,key),val),key
    # Only substitute live data dependencies. The offline archive module would
    # disable mj_step globally. Do not import it, even temporarily.
    w=ModuleType('world')
    w.__file__=str(root/'world.py')
    w.arc=SimpleNamespace(lim=lim,spec=spec,sch=sch,b=b,phases={'OUTBOUND':ph,
        'RETURN':Phase(spec.outbound_goal_target_rad,spec.start_return_target_rad)})
    src=(precompiled.src if precompiled else Path(w.__file__).read_text()).split('@lru_cache(None)')[0]
    lines=[s for s in src.splitlines() if not s.startswith(('import common as arc','assert arc.matched',
            'assert arc.b.sequence','assert arc.PARAMETERS'))]
    sys.path[:0]=[str(root),str(root.parent/'MF-0')]
    prior={k:sys.modules.pop(k,None) for k in ('world','search','path','domain','score','core')}
    if precompiled:sys.meta_path.insert(0,precompiled)
    try:
        sys.modules['world']=w
        exec(compile('\n'.join(lines),'<BAT-0 live world>', 'exec'),vars(w))
        import search
        for key in ('V','A','ROM'):assert np.array_equal(getattr(w,key),v[key])
        assert np.array_equal(w.K,v['curvature']) and w.FLOOR==v['nominal_floor']
        return w,search
    finally:
        if precompiled:sys.meta_path.remove(precompiled)
        del sys.path[:2]
        for k,old in prior.items():
            if old is None:sys.modules.pop(k,None)
            else:sys.modules[k]=old

def jet(x):
    return np.array([x.q_rad,x.dq_rad_s,x.ddq_rad_s2])

def clean(x):
    if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return list(map(clean,x))
    if isinstance(x,np.ndarray):return clean(x.tolist())
    if isinstance(x,np.generic):return clean(x.item())
    if isinstance(x,float) and not np.isfinite(x):return None
    return x

def encode(s):
    return dict(digest=s.digest,start=s.coordinates.start,goal=s.coordinates.goal,
        target=s.candidate.q_waypoint_rad,phase=s.candidate.phase.value,duration=s.duration_s,
        pieces=[dict(T=str(piece_time(p)),coef=[list(map(str,c)) for c in p.coefficients]) for p in s.plan.pieces])

class BAT:
    def __init__(self,mode,lim,spec,sch,b,ph):
        self.w,self.lib=load_math(lim,spec,sch,b,ph)
        self.mode=mode
        self.rows=[]
        self.pools=[]
        self.active=None
        self.proof=None
        self.sch,self.b=sch,b
        self.eta=None

    def review(self,owner,kw,record):
        now=kw['epoch_s']
        ph=kw['phase']
        phase=kw['task_phase'].value
        same=self.active and self.active['phase']==phase
        x=kw['x']
        held=owner.schedule if same else None
        elapsed=owner.elapsed(now) if same else 0.
        if held is not None:
            if held.digest!=self.active['digest'] or owner.schedule_epoch_s!=self.active['time_s']:
                raise Denied('OWNER_IDENTITY')
            st=held.plan.sample(elapsed)
        else:
            st=State(ph.sign*(x.q_rad-ph.start),ph.sign*x.dq_rad_s,ph.sign*x.ddq_rad_s2)
        if np.max(abs(np.array(ph.physical(st))-jet(x)))>1e-10:raise Denied('OWNER_JET')
        y=self.w.Input(str(len(self.rows)),'D',phase,now,ph,st,
            self.w.GO if phase=='OUTBOUND' else np.deg2rad([5.5,10.]),
            np.array(kw['observed']),kw['wrench'],held=held,elapsed=elapsed,
            source=self.active['origin'] if same else None,proof=self.proof if same else None)
        if max(abs(y.residual()-kw['residual']))>1e-9:raise Denied('M0_MISMATCH')
        fixed=bool(same and self.mode=='A')
        r=record
        r.update(input=y.row(),plan_call=not fixed,selected=None,normal_rest=False)
        self.rows.append(r)
        tic=time.monotonic_ns()
        if fixed:
            e=self.lib.Search(y,'B',True)
            s,e.held_status=self.lib.suffix(y)
            e.inc=e.chosen=e.old(s,'inc')
            e.held_status=('passed' if e.inc else 'rejected') if s else e.held_status
            e.fresh=None
            e.box=None
            e.why='committed'
        else:
            e=self.lib.plan(y,'B',details=True)
        toc=time.monotonic_ns()
        c=e.chosen
        self.pools.append(e)
        r.update(solve_ms=(toc-tic)*1e-6,bat_ns=dict(e.stats),counts=dict(e.counts),
                 box=e.box,domain=e.why,incumbent=e.held_status,fresh=bool(e.fresh),
                 start_ns=tic,selection_ns=toc,mode='REVIEW' if fixed else 'PLAN')
        if c is None:raise Denied('COMMITTED_INVALID' if fixed else 'NO_LEGAL_PLAN')
        inc=c is e.inc
        s=c.s
        origin=self.active['origin'] if inc else now
        eta=now+s.duration_s
        r.update(selected='committed' if fixed else 'inc' if inc else 'new',
            digest=s.digest,choice=c.row(),origin=origin,
            origin_digest=self.active['origin_digest'] if inc else s.digest,
            origin_host_ns=self.active['origin_host_ns'] if inc else toc,age_s=now-origin,
            eta_s=eta,eta_delta_s=eta-self.eta if same else None,
            duration_s=s.duration_s,motion_window_s=min(.05,s.duration_s))
        self.eta=eta
        if inc:
            # suffix() verifies the immutable proof, clock, exact restriction,
            # endpoint identity and join before the current physical screens.
            self.proof=(s.digest,*self.proof[1:])
        else:
            self.proof=self.w.motion_proof(s)
        end=s.sample(s.duration_s)
        if np.any(end.dq_rad_s) or np.any(end.ddq_rad_s2) or max(abs(end.q_rad-y.target))>1e-12:
            raise Denied('NONSTATIONARY_END')
        r['proof_ms']=(time.monotonic_ns()-toc)*1e-6
        self.active=r
        return NormalPacket(s,model_key(self.b,self.sch.clearance_evaluator),kw['source']),r

    def archive(self,folder):
        # After the task has stopped, finish counting legal rows on the exact
        # already-generated pools. Never return these results to the selector.
        with gzip.open(folder/'candidates.jsonl.gz','wt') as writer, gzip.open(folder/'schedules.jsonl.gz','wt') as refs:
            for r,e in zip(self.rows,self.pools):
                if e.chosen:
                    refs.write(json.dumps(clean(dict(id=e.x.id,**encode(e.chosen.s))),allow_nan=False)+'\n')
                rows=[dict(d,audit=d['status']) for d in e.fail]
                for g in e.groups:
                    for j,status in enumerate(g.reason):
                        outcome=status
                        if status in ('screened','review_cap'):
                            if not self.lib.continuous(g.b,j)[0]:outcome='continuous'
                            else:
                                try:self.lib.assemble(g.b,j)
                                except ValueError as exc:outcome=str(exc)
                                else:outcome='passed'
                        rows.append(dict(g.row(j),audit=outcome))
                for d in rows:writer.write(json.dumps(clean(d),allow_nan=False)+'\n')
                r.update(audit=dict(Counter(d['audit'] for d in rows)),
                    online=dict(Counter(d['status'] for d in rows)),
                    legal_new=sum(d['audit']=='passed' and d['lane']!='inc' for d in rows),
                    legal=sum(d['audit']=='passed' for d in rows))
        (folder/'planning.json').write_text(json.dumps(clean(self.rows),allow_nan=False,indent=1))
