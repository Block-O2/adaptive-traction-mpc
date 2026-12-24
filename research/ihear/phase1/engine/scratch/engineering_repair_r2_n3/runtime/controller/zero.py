from context_p2 import *
setup()
from exact_cache import install as install_cache
install_cache()
from time import perf_counter
from dataclasses import replace
import numpy as np, traceback
from reference import build,qualified
from fixtures import native_context
from exact_runtime_reference import ExactSchedule,ExactPlan,ExactPiece
from fractions import Fraction as F
from native_reference_owner import NativeReferenceOwner
from event_coverage import prepare_events
from traction_mpc_stage5.task import TaskPhase
from traction_mpc_stage5.full3d_adaptive_integration_v1 import runtime as rt
from traction_mpc_stage5.human_waypoint_scheduler import _quintic_coefficients
from phase_coordinates import Phase
out=P/'zero'
out.mkdir(exist_ok=True)
sys.argv=[__file__,str(out)]
# Retain the registered model, suppress physics exactly as in the historical
# zero-step harness. Parameterize the synthetic pose and history for RETURN.
source=(G/'native_fault_probe.py').read_text()
source=source[:source.index('def main():')]
source=source.replace("def fixture(name):","def fixture(name, returning=False):").replace("runtime=rt._initialize","pose=np.deg2rad([55.,10.]) if returning else np.array(spec.start_return_target_rad)\n    runtime=rt._initialize").replace("'stage1g_software_fixture',np.array(spec.start_return_target_rad)","'stage1g_software_fixture',pose").replace("out/name,None,0.,np.array(spec.start_return_target_rad)","out/name,None,0.,pose")
source=source.replace("ph=Phase(q,spec.outbound_goal_target_rad);p=make_witness(State([0,0],v,a),np.array([.05,.06]),.1,ph,lim);s=convert(schedule(p,ph,TaskPhase.OUTBOUND))","taskphase=TaskPhase.RETURN if returning else TaskPhase.OUTBOUND; goal=np.array(spec.start_return_target_rad if returning else spec.outbound_goal_target_rad); ph=Phase(q,goal); p=make_witness(State([0,0],ph.sign*v,ph.sign*a),np.array([.05,0.] if returning else [.05,.06]),.1,ph,lim,checked=False);s=convert(schedule(p,ph,taskphase))")
source=source.replace("v=np.array([.02,.03]);a=np.array([.1,.2]);","v=np.array([-.02,0.] if returning else [.02,.03]);a=np.array([-.1,0.] if returning else [.1,.2]);").replace("phase=TaskPhase.OUTBOUND,expected_key","phase=taskphase,expected_key")
# Only the tested offer and the old-owner control require a complete bundle.
source=source.replace("cov=prepare_events(s,sch,b,[0,0],0.,epoch,through_s=.100)","cov=None")
(SRC/'zero_fixture.py').write_text(source)
from zero_fixture import fixture
def write(name,value):
    (out/name).write_text(json.dumps(rt._jsonable(value),allow_nan=False))
def req(life,t): 
    r=life.request('PILOT2_ZERO',t,asynchronous=False)
    life.compute(r,lambda:None)
    return r
def run(name,returning):
    row={}
    runtime=None
    try:
        runtime,life,wall,tx,r,inc,kw=fixture(name,returning)
        x=inc.sample(0)
        tx.owner=NativeReferenceOwner((x.q_rad,x.dq_rad_s,x.ddq_rad_s2),runtime=runtime,epoch_s=kw['epoch'])
        # D initial nonzero-acceleration ownership here is a software fixture.
        _,spec,_,limits=native_context()
        offset=kw['observation'].as_array()[:2]-x.q_rad
        sig=-1 if returning else 1
        jerk=sig*np.array([1.,0. if returning else 1.5])
        s=build(x,jerk,inc,limits,hold_axis=1 if returning else None)
        row['start']=vars(x);row['commit']=vars(s.sample(.04));row['end']=vars(s.sample(s.duration_s))
        cov=qualified(s,tx.scheduler,tx.belief,offset,0.,kw['epoch'],row)
        kw['coverage']=cov
        t=perf_counter()
        _,first=tx.activate(r,s,**kw)
        row['admit_ms']=1000*(perf_counter()-t);row['first']=first
        assert tx.owner.schedule is s and first['stage1g_reference_schedule_digest']==s.digest and first['applied'] and first['supervisor_mode']=='TRACK' and first['native_steps']==0
        row['negatives']=[]
        for kind in ('expired','version','discontinuous','protection','wrong_certificate'):
            opts=dict(kw);test=s
            if kind=='expired':opts['observation']=replace(opts['observation'],sample_timestamp_s=opts['epoch']-.100);opts['measurement']=replace(opts['measurement'],sample_time_s=opts['epoch']-.100)
            if kind=='version':opts['expected_key']=('obsolete',)
            if kind=='discontinuous':test=s.suffix(.005)
            if kind=='protection':opts['observed_a']=2*np.array(spec.task_joint_acceleration_limit_rad_s2)
            if kind=='wrong_certificate':opts['coverage']=replace(cov,digest='other-reference')
            n=len(wall.applied_commands)
            try:tx.activate(req(life,kw['measurement'].sample_time_s),test,**opts)
            except (ValueError,RuntimeError) as e:
                row['negatives'].append(dict(kind=kind,reason=str(e),retained=tx.owner.schedule is s,writes=len(wall.applied_commands)-n))
            else:raise AssertionError('unexpected acceptance '+kind)
            assert tx.owner.schedule is s and len(wall.applied_commands)==n
        emit={k:kw[k] for k in ('epoch','observation','interface','measurement','phase','expected_key')}
        _,carry=tx.emit(**emit)
        row['carry']=carry
        _,stop=tx.stop(req(life,kw['measurement'].sample_time_s),s,cov,**emit,phase_elapsed_s=0.)
        row['stop']=stop
        assert tx.owner.schedule is cov.at(0.).schedule and stop['applied'] and stop['native_steps']==0 and wall.steps==0
        row['ok']=True
    except Exception as e:row.update(ok=False,error=repr(e),trace=traceback.format_exc())
    finally:
        if runtime:
            wall.active=False;wall.release_runtime_maintenance();life.close('PILOT2_ZERO')
        write(name+'.json',row)
        print(name,row.get('ok'),row.get('trace',''),flush=True)
for name,ret in [('outbound',False),('return_hold',True)]:run(name,ret)


