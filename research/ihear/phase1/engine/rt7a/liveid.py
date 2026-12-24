"""Record the stock V2.2 commissioning estimator in memory, flush after stopping."""
import os, json, time, hashlib, gzip, dataclasses as dc
from pathlib import Path
import numpy as np
import mujoco

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def case_for(nominal):
    root=Path('../ihear_cross_patient_b_h150_v1')
    p=os.environ['XH_PERSON']
    reg=json.loads((root/'VIRTUAL_PATIENT_COHORT.json').read_bytes())['patients'][int(p[1:])]
    x=json.loads((root/reg['case_path']).read_bytes())
    assert reg['patient_id']==p and hashlib.sha256((root/reg['case_path']).read_bytes()).hexdigest()==reg['case_sha256']
    assert dict(x,physical=nominal['physical'])==nominal
    return x

def clock():
    return [time.monotonic_ns(),time.thread_time_ns(),time.process_time_ns()]

class LiveID:
    def __init__(self,rt,dest):
        self.rt=rt
        self.path=Path(dest)
        self.original=rt._fit_and_replay_commissioning
        self.r={'identifier':'ON','qualification_arm':'commissioning_only','task_update':False,
                'pid':os.getpid(),'estimator_source':hashlib.sha256(Path(rt.__file__).read_bytes()).hexdigest()}
        self.samples=None
        self.up=None
        self.data=None
        if os.environ['XH_MODE']=='compute':
            session=rt.ScientificPhysicsSession
            self.times=[]
            capture=session.capture
            def timed(w,*a,**kw):
                self.times.append((w.steps,*clock()))
                return capture(w,*a,**kw)
            session.capture=timed
    def initialize(self,d):
        self.data=d
        p=d['plant']
        self.r.update(q0=p.data.qpos.copy(),v0=p.data.qvel.copy(),ctrl0=p.data.ctrl.copy(),
                      neutral=p.neutral_robot_q.copy(),prior=dc.asdict(d['model']),
                      prior_sha=digest(self.rt._jsonable(dc.asdict(d['model']))),
                      start_s=p.data.time, measuring=dc.asdict(d['measurement_layer'].case))
        assert p.data.time==0 and self.up is None
        self.r['active_start']=clock()
        return d
    def fit(self,samples,prior):
        assert self.samples is None and samples and self.data is not None
        self.samples=samples
        self.r['fit_start']=clock()
        self.r['plant_at_fit']=self.data['plant'].data.time
        fit,up,updates=self.original(samples,prior)
        self.r['fit_finish']=clock()
        self.fitobj=fit
        self.up=up
        self.updates=updates
        self.at_fit=up.snapshot()
        assert fit.accepted and len(updates)>0 and updates[-1]['time_s']<=self.r['plant_at_fit']+1e-9
        return fit,up,updates
    def finish(self):
        d=self.data
        if hasattr(self,'times'):
            np.save(self.path/'compute.npy',np.asarray(self.times,dtype=np.int64))
        if d is not None:
            self.r['plant_end_s']=d['plant'].data.time
            self.r['post_q']=d['plant'].data.qpos.copy()
            self.r['post_v']=d['plant'].data.qvel.copy()
            self.r['model_sequence_end']=d.get('model_sequence')
            self.r['active_end_upper_bound']=clock()
        if self.samples is not None:
            self.r['count']=len(self.samples)
            with gzip.open(self.path/'identification.json.gz','wt',compresslevel=3) as f:
                json.dump(self.rt._jsonable(dict(samples=self.samples,updates=getattr(self,'updates',[]))),f,allow_nan=False)
        if self.up is not None:
            b=self.at_fit.value_state_record()
            sha=digest(b)
            end=digest(self.up.snapshot().value_state_record())
            mm=lambda x:digest(self.rt._jsonable(dc.asdict(x)))
            self.r.update(geometry=dc.asdict(self.fitobj),belief=b,fit_sha=sha,end_sha=end,
                model_sha=mm(self.at_fit.human_model()),active_model_sha=mm(d['model']),
                contract_model_sha=mm(d['contract'].human_model),unchanged=(sha==end))
            assert sha==end
        (self.path/'id.json').write_text(json.dumps(self.rt._jsonable(self.r),indent=1,allow_nan=False))
