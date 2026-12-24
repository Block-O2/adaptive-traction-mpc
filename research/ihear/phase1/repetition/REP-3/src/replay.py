"""Read-only TASK replay. Only the recorder can start spin. No Permit, Slot or Writer here."""
import gzip
import hashlib
import inspect
import json
import pickle
import sys
from pathlib import Path
from types import SimpleNamespace as Box
from dataclasses import replace
import numpy as np
import admission, preparation as prep, prepared, kernels
from common import (lab, rt, speed, worker, tier3, P, guard6, require, handoff, upper, revised, rigid)
from task import Task
from sensors import validate
from traction_mpc_stage5.full3d_adaptive_integration_v1.applied_reference_history import AppliedReferenceMotionHistory

def data(name='input'):
    # Only load local, checksum-verified captures.
    source=Path('../BAT-4B.4-A')
    path=source/'evidence'/(name+'.pkl.gz')
    manifest=(source/'results/originals.csv').read_text()
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    assert any(line.startswith('work/'+json.loads((source/'results/source.json').read_text())['source']+'/'+path.name+',')
               and line.endswith(sha) for line in manifest.splitlines())
    with gzip.open(path,'rb') as h:rows=pickle.load(h)
    assert len(rows)==2394
    if name=='input':
        # Process-local addresses change after serialization. Check a bijection for all
        # five identity slots, preserving every non-address part of the captured seal.
        fwd,rev={},{}
        for x in rows:
            old=x.sealed[0]
            p=x.plan
            new=list(old)
            for i,v in zip((0,1,4,8,9),(p,p.s,p.lease,upper.belief,upper.cl)):
                assert fwd.setdefault(old[i],id(v))==id(v) and rev.setdefault(id(v),old[i])==old[i]
                new[i]=id(v)
            x.sealed=(tuple(new),*x.sealed[1:])
    return rows

def readonly_body(module=kernels):
    # Copy the P1 code up to the guard. Omit the two deferred writer closures.
    src=inspect.getsource(module._execute_interval)
    head=src[:src.index('    def commit(receipt):')]
    tail=src[src.index('    before_steps ='):src.index('            check(command,')]
    src=head+tail+'''            return command, decision, command_result, attempt, filter_unchanged, torque_unsaturated, actual_target_check
        raise RuntimeError("offline TRACK contract")
    finally:
        pass
'''
    assert not any(n in src for n in ('apply_executable_command','wall.apply(', 'wall.prepare_apply(', 'step_native','commit_applied'))
    ns={}
    exec(compile('from __future__ import annotations\n'+src,'<spin to guard>','exec'),ns)
    return ns['_execute_interval']

def as_result(j,cmd,dec,r,a,same,unsat,geom,pred):
    fr=r.filter_result
    return Box(j=j,cmd=cmd,status=fr.status,mode=dec.mode,same=same,unsat=unsat,geom=geom,
        pd=(r.desired_human_acceleration_rad_s2,r.generalized_action_nm,r.acceleration_margin_rad_s2,
            r.motion_envelope_acceleration_rad_s2,r.motion_envelope_history_valid,r.motion_envelope_hold,
            r.pd_request_limit_exceeded_diagnostic),inc=a['incremental_acceleration_projection'],
        clearance=a['clearance_feedback'],motion=a['actual_reference_motion_check'],pred=pred,solver=dec.status,
        proof=admission.signature(cmd),filter=(fr.action_nm, fr.nominal_sagittal_wrench, fr.filtered_sagittal_wrench,
        fr.null_sagittal_wrench,fr.lambda_value,fr.intervention_coordinate_norm,fr.force_intervention_norm_n,
        fr.moment_intervention_norm_nm,fr.torque_residual_nm,fr.torque_exactly_preserved),
        allocated=fr.filtered_preview.allocation['force_norm_n'])

class Candidate:
    # Bind *unmodified* P1 methods to a private offline context, not a Task instance.
    prepared_map=Task.prepared_map
    tool=Task.tool
    response=Task.response

    def __init__(self):
        admission.bind_grid(40960)
        prepared.static()
        r=self.r=Box(m=20,oracle=False,initial=prep.entry_split(), arm=admission.execute_with(None))
        prep.configure_reuse(r)
        prep.measure_geometry(r)
        r.pair_with(lab.cl.envelope)
        worker.apply_arm(5)
        tier3.sleeve=r.correction
        p=r.view_d5=lab.sensor_plant()
        a=r.track_robot=p._measured_robot_model
        r.track_handle,r.track_data=a.model._address,a.data._address
        p._control_velocity_robot_model=a
        self.checkmap=False
        self.tools=self.hits=self.readmaps=0
        self.h=h=rt.HumanWaypointMPCShadowContractV1(lab.spec,lab.mo,lab.alloc)
        h.prepare=self.prepared_map
        self.guard=prepared.seal(h.spec,h.human_model,h.cuff_allocator,lab.belief,lab.cl.envelope,h.position_gain,h.velocity_gain)
        z=np.zeros(2)
        h.reference_motion_history=AppliedReferenceMotionHistory(lambda:self.f.t,z,z,0.)
        hist=lab.CommandResponseHistory()
        self.history_query=hist.average
        hist.average=self.response
        self.d=dict(plant=p,contract=h,command_response_history=hist,monitor=Box(latest=Box()),
                    model=lab.mo,allocator=lab.alloc,supervisor=lab.Stage5LoadedTrackBrakeSupervisor(),
                    autonomous_recovery_options=lab.q0['autonomous_recovery_options'],model_sequence=351,
                    wall_session=True,incremental_clearance_history_initialized=True,execution_attempts=[])
        func=kernels.mount(readonly_body(),r.arm.__wrapped__.__globals__,tool_increment_certificate=self.tool)
        self.execute=lab.tick42.scoped(func)
        self.pred=r.first_pred
        self.ext=None

    def prepare(self,x):
        # Exactly one eligible plan and a real sensor sample are provided by the tape.
        p,f,phase=x.plan,x.f,x.phase
        k=f.k
        require(x.step==40960+20*k and x.parent==2048+k==x.response[-1]['receipt_index']
                and x.version==3*(f.rep-1)+(upper.OUT,upper.HOLD,upper.RET).index(phase),'PARENT_PHASE')
        require(p.valid(k) and p.phase is p.s.candidate.phase and p.source<=k,'PLAN_EXPIRY')
        j=lab.jet(p.x(k))
        if phase is not p.phase:
            require(revised.overlap(p,f,phase,x.evidence,j) or
               ((p.phase,phase) in ((upper.OUT,upper.HOLD),(upper.HOLD,upper.RET)) and p.valid(k)
                and x.evidence is not None and x.evidence<=k and (p.kind=='rest' or (k-p.begin)*.005>=p.s.duration_s)
                and not np.any(j[1:]) and rt.in_original_terminal_box(lab.spec,j[0],upper.go)
                and np.array_equal(lab.jet(p.x(k+1)),j)),'PHASE_MISMATCH')
        require(x.model==351 and guard6.same(self.guard) and revised.version(p)==x.sealed
                and revised.environment()==revised.ENV,'VERSION')
        require(handoff.context(f,p),'STATE')
        if k==p.begin:require(handoff.reserve(f.obs.as_array()[2:],f.slow,j),'ARRIVAL_RESERVE')
        require(f.witness==f.t and f.native_step==x.step,'WRONG_SENSOR_SOURCE')
        validate(f.meas,x.cuff,f.t,*x.sensor_limits)
        self.plan,self.f,self.ref,self.map_bundle=p,f,j,x.bundle
        return j

    def original(self,x,j):
        d=self.d
        f,p=x.f,x.plan
        self.weighted=None
        d['plant'].data.time=f.t
        d['last_command']=Box(force_total_n=x.prev.f,moment_total_nm=x.prev.m,joint_torque_command_nm=x.prev.tau)
        d.update(last_command_robot_position_m=x.prev.p,last_command_source_sample_s=x.prev_s,
                 last_command_receipt_physics_s=x.prev_t)
        d['command_response_history'].rows=x.response
        h=self.h.reference_motion_history
        h.samples,h.valid_since=list(x.samples),x.since
        latest=d['monitor'].latest
        latest.fast_motion_valid,latest.sample_timestamp_s=x.valid,x.stamp
        latest.fast_alignment_interval_s,latest.fast_motion_acceleration_rad_s2=x.dt,f.fast
        d['execution_attempts'].clear()
        d['supervisor'].mode=x.mode
        cmd,dec,r,a,same,unsat,geom=admission.feedback(self.execute,d,f,p,j)
        self.last_filter=replace(r.filter_result,computation_ms=0.)
        require(dec.mode=='TRACK' and same and unsat and geom and geom['feasible'],'FEEDBACK_OR_GEOMETRY')
        if getattr(self,'under_test',False):
            pred=self.core.consume(cmd)
        else:
            pred=self.pred.predict(f,d,cmd)
            if f.k==p.begin:require(handoff.reserve(pred[0].v,pred[0].a,j),'PREDICTED_RESERVE')
        return as_result(j,cmd,dec,r,a,same,unsat,geom,pred)

    def run(self,x,arm):
        speed.begin_frame()
        try:
            j=self.prepare(x)
            out=arm(x,j)
            # Non-authorizing, immutable identity. No one-shot permit or publication.
            return (x.step,x.parent,x.phase.value,x.version,x.plan.lease.request,x.plan.lease.digest,
                    j.tobytes(),out)
        finally:speed.end_frame()

if __name__=='__main__':
    c=Candidate()
    xs=data()
    print('settings',c.r.track_robot,c.r.view_d5.translational_velocity_feedback_source)
    for x in (xs[0],xs[1137],xs[1238],xs[-1]):
        print(x.f.k,c.run(x,c.original)[-1].pd)
    print(vars(c.r).keys(),c.r.robot_same,c.r.robot_miss)
