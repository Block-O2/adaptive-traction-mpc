"""Isolated non-trajectory boundary probes. No output or control instance."""
import csv, copy, os
from pathlib import Path
from dataclasses import replace
import numpy as np
from replay import Candidate, data, prep, P
from task_cpp_adapter import Native
from validate import equal

def main():
    c=Candidate()
    ext=Native(c)
    xs=data()
    cases=[]
    def probe(tag,k,change,expected):
        x=copy.deepcopy(xs[k])
        # deepcopy only the perturbable fields; the original plan version is an identity seal.
        x.plan,x.sealed=xs[k].plan,xs[k].sealed
        change(x)
        out=[]
        for arm in (c.original,ext):
            try: y=c.run(x,arm)[-1]
            except (ValueError,RuntimeError,P.Deny) as e:y=str(e)
            out.append(y)
        if isinstance(out[0],str):
            status=out[0]
            assert status==out[1],(tag,status,out[1])
        else:
            equal(*out,path=tag)
            status='accepted'
        assert status==expected,(tag,status,expected)
        cases.append(dict(name=tag,k=k,A=status,B=status,incremental=int(status=='accepted' and out[0].inc['active']),
                          clearance=int(status=='accepted' and out[0].clearance['active'])))
        print(cases[-1])

    probe('wrong_parent',0,lambda x:setattr(x,'parent',2047),'PARENT_PHASE')
    probe('old_phase_evidence',1137,lambda x:setattr(x,'evidence',None),'PHASE_MISMATCH')
    probe('new_phase_evidence',1238,lambda x:setattr(x,'evidence',1239),'PHASE_MISMATCH')
    probe('wrong_lease',110,lambda x:setattr(x,'plan',xs[109].plan),'PLAN_EXPIRY')
    probe('old_map',100,lambda x:setattr(x,'bundle',xs[90].bundle),'MAP_OWNER')
    probe('wrong_version',100,lambda x:setattr(x,'sealed',xs[90].sealed),'VERSION')
    probe('encoder_age',1200,lambda x:setattr(x.f,'meas',replace(x.f.meas,control_velocity_sample_time_s=x.f.t-.005)),'ROBOT_ENCODER_NOT_FRESH')
    probe('invalid_motion',1239,lambda x:setattr(x,'valid',False),'INCREMENTAL_CLEARANCE_LOST_ALIGNED_CAUSAL_HISTORY')
    probe('response_gap',101,lambda x:setattr(x,'response',tuple(dict(z,time_s=x.f.t) for z in x.response)),'COMMAND_RESPONSE_WINDOW_NOT_COVERED')
    probe('short_history',101,lambda x:setattr(x,'since',x.f.t),'waypoint motion-envelope history is invalid and progress is not held')
    for tag,t,reason in [('torque_at',P.MAXT[0],'accepted'),('torque_over',np.nextafter(P.MAXT[0],np.inf),'TORQUE')]:
        probe(tag,2333,lambda x:setattr(x,'prev',replace(x.prev,tau=np.r_[t,x.prev.tau[1:]])),reason)
    for name in ('force','moment'):
        field='measured_force_world_n' if name=='force' else 'measured_moment_world_nm'
        v=np.array([np.nextafter(P.I[name],np.inf),0.,0.])
        probe(name+'_over',101,lambda x:setattr(x.f,'it',replace(x.f.it,**{field:v})),'MEASURED_'+name.upper())
    # Synthetic high acceleration only in an isolated copy. Exercise projection and active set.
    probe('clearance_projection',0,lambda x:setattr(x.f,'fast',np.array([-3.,1.])),'accepted')
    probe('box_projection',1,lambda x:setattr(x.f,'fast',np.array([4.9,2.])),'accepted')
    assert cases[-2]['clearance']==cases[-1]['incremental']==1
    assert ext.fallback==0
    with (Path(os.environ.get('B44_RESULT','.'))/'tables/probes.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,cases[0]);w.writeheader();w.writerows(cases)

if __name__=='__main__':
    with prep.symmetric_limit():main()
