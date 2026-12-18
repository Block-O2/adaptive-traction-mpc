"""Offline scientific input delay established at epoch 0. Never authorize a 21st step."""
from boot import *
import contextlib
from run9 import ScientificPhysicsSession as W
from traction_mpc_stage4.measurement import CausalMeasurementLayer
from traction_mpc_stage5.controller_interface import InterfaceAwareHumanStateObserver
from unittest.mock import patch
import copy
# Preserve the existing physical estimator and motion-authority math on a separate sampling
# *phase* for the existing instantaneous ScientificGuard. No access to controller outputs.
class Boundary:
    def __init__(self,w):
        layer=w.runtime['measurement_layer']
        self.layer=CausalMeasurementLayer(layer.case,w.plant.observe(),layer.preprocessing)
        self.observer=InterfaceAwareHumanStateObserver()
        self.monitor=rt.SplitAccelerationMonitorV1()
        self.count=0
    def read(self,w):
        d=w.runtime
        m=self.layer.update(w.plant.observe()) if self.count else self.layer.current
        self.count+=1
        t=w.plant.data.time
        if not m.new_sample or abs(m.sample_time_s-t)>1e-10:raise ValueError('VETO_SAMPLE_GRID')
        o,it=self.observer.update(m,d['model'],human_model_version='belief_'+str(d.get('model_sequence','prior')))
        c=d['last_command']
        z=self.monitor.update(sample_timestamp_s=o.sample_timestamp_s,estimated_dq_rad_s=o.as_array()[2:],
          cuff_force_world_n=it.measured_force_world_n,cuff_moment_world_nm=it.measured_moment_world_nm,
          interface_translation_human_m=it.displacement_human_m,interface_velocity_human_m_s=it.velocity_human_m_s,
          interface_rotation_human_rad=it.rotation_error_human_rad,interface_angular_velocity_human_rad_s=it.angular_velocity_human_rad_s,
          command_wrench_world=c.wrench_total_world,robot_joint_torque_command_nm=c.joint_torque_command_nm)
        self.last=(o,it,m,z)
        return self.last
def verify_active(w):
    r=w.applied_commands[w.active_receipt_index]
    if not r['applied'] or r['native_steps']>=20 or r['end_physics_s']!=w.plant.data.time:raise ValueError('EXPIRED')
    if (not np.array_equal(r['command_torque_nm'],w.plant.data.ctrl[w.plant.actuator_ids]) or
        not np.array_equal(r['command_torque_nm'],w.plant.last_joint_torque)):raise ValueError('TORQUE_OWNER')
    return r
def step(w):
    r=verify_active(w)
    if w.stop_check is not None:w.stop_check()
    n=w.steps
    w._step()
    if w.steps!=n+1 or w.limit_violations:raise ValueError(('OLD_COMMAND_VETO',w.limit_violations))
def phase_apply(m):
    # Native-step phase is the only alignment change. The same frozen scientific functions
    # still reject wrong sensor ages, roll back failed writes and commit the actual receipt.
    s=textwrap.dedent(inspect.getsource(W.apply))
    key='if self.steps % self.sensor_steps:'
    lookup='next(i for i, row in enumerate(self.applied_commands)\n                                         if row is receipt)'
    assert s.count(key)==1
    s=s.replace(key,'if self.steps % self.sensor_steps != m:')
    ns=dict(W.apply.__globals__,m=m)
    exec(compile(s,'<ScientificPhysicsSession.apply with fixed phase>','exec'),ns)
    (out/'apply.txt').write_text(s)
    return ns['apply']
@contextlib.contextmanager
def shifted(m):
    assert 0<=m<20
    orig=W.prepare_apply
    def prepare(w,command,*,source_sample_time_s):
        if not w.active or w.steps%20 or abs(w.plant.data.time-source_sample_time_s)>1.e-10:raise ValueError('PHASE_SOURCE')
        if w.active_receipt_index==0 and not w.steps:
            run9.index_fresh(w)
            assert w.applied_commands[0]['origin']=='offline validated support continuing into active epoch'
        for _ in range(m):step(w)
        prev=w.applied_commands[w.active_receipt_index]
        if prev['native_steps']!=(m if not w.active_receipt_index else 20):raise ValueError('PARENT_INTERVAL')
        # The second-phase observation is needed only by TASK. Seed it on
        # recovery to establish its real windows. It never drives commissioning.
        if m and w.phase_records[-1]['phase']!='COMMISSIONING':
            if not hasattr(w,'veto'):w.veto=Boundary(w)
            w.veto.read(w)
        r=orig(w,command,source_sample_time_s=source_sample_time_s)
        r.update(effect_step=w.steps,source_step=w.steps-m,parent=w.active_receipt_index)
        return r
    def advance(w):
        if not w.active or w.steps%20!=m:raise ValueError('PHASE')
        for _ in range(20-m):step(w)
    with patch.object(W,'prepare_apply',prepare),patch.object(W,'apply',phase_apply(m)),patch.object(W,'next_control_tick',advance):
        yield
def verify_prefix(loc,m):
    d=loc['runtime'];w=d['wall_session'];p=d['plant'];a=w.applied_commands
    assert w.steps%20==0 and w.steps==20*(len(a)-1) and w.active_receipt_index==len(a)-1
    assert all(x['applied'] and x['native_steps']==(m if not i else 20 if i<len(a)-1 else 20-m) and
       (not i or (x['parent']==i-1 and x['receipt_index']==i and x['source_step']==(i-1)*20 and x['effect_step']==(i-1)*20+m and
                 x['start_physics_s']==a[i-1]['end_physics_s'] and x['apply_ns']>=x['source_capture_ns'])) for i,x in enumerate(a))
    z=d['command_response_history'].rows
    assert z[-1]['receipt_index']==len(a)-1
    assert len(w.native_states)==w.steps
    ids=np.r_[np.zeros(m,int),np.arange(w.steps-m)//20+1]
    for j,r in enumerate(w.native_states):
        if not np.array_equal(r['command_torque_nm'],a[ids[j]]['command_torque_nm']):raise RuntimeError('OWNER')
    np.savez_compressed(out/'prefix.npz',id=ids,tau=np.array([r['command_torque_nm'] for r in a]),steps=[r['native_steps'] for r in a],
        sample=[r.get('source_capture_ns',0) for r in a],apply=[r['apply_ns'] or 0 for r in a],time=[r['start_physics_s'] for r in a],
        end=[r['end_physics_s'] for r in a],src=[r.get('source_sample_time_s',-1.) for r in a],
        q=np.array([r['qpos_evaluation_only'] for r in w.native_states]),dq=np.array([r['qvel_evaluation_only'] for r in w.native_states]))
    if m:
        f,g,detail=d['command_response_history'].average(p.data.time-.005,p.data.time,loc['interface'].human_position_world_m)
        weights=[v['weight'] for v in detail['contributions'] if v['weight']>1.e-8]
        assert np.allclose(weights,[m/20.,1-m/20.],rtol=0,atol=1e-9)
        print('weighted',weights,w.veto.count)
    return proof(loc)
if __name__=='__main__':
    m=int(sys.argv[1])
    with shifted(m):start(lambda loc:verify_prefix(loc,m))
