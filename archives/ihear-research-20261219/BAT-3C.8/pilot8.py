from rest7 import *
from traction_mpc_stage4.measurement import CausalMeasurementLayer
from traction_mpc_stage5.full3d_adaptive_integration_v1.scientific_scheduler import ScientificPhysicsSession
from native_checks import CompactGuard
from indexed_scientific import Indexed
import accel
FastMonitor=lab.FastTruePhysicsMonitor
Path('data/FastMonitor.txt').write_text(inspect.getsource(FastMonitor))
def plant():
    p=lab.sensor_plant()
    for key in ('last_joint_torque','last_unclipped_joint_torque','last_force','last_moment'):
        setattr(p,key,q0['plant'][key].copy())
    code=mujoco.mjtState.mjSTATE_INTEGRATION
    mujoco.mj_setState(p.model,p.data,lab.o['integration'],code)
    p._refresh()
    mujoco.mj_setState(p.model,p.data,lab.o['integration'],code)
    return p
def layer(p):
    q=q0['measurement_layer']
    return CausalMeasurementLayer(lab.revive(q['case']),p.observe(),lab.revive(q['preprocessing']))
class Guard(CompactGuard):
    def __init__(self,p,w):
        self.plant=p;self.wall=w;self.spec=spec;self.config=lab.o['config']
        self.ids=[p.model.geom(k).id for k in self.parts]
        self.size=p.model.geom_size[self.ids,:2]
        self.capsules=p.model.geom_type[self.ids]==mujoco.mjtGeom.mjGEOM_CAPSULE
        self.native=[];self.b_fallback=0
    def fail(self,reason):raise RuntimeError(reason)
    def physical(self):accel.monitor(self,rt.CR12_VELOCITY_LIMITS_RAD_S,CompactGuard.physical)
def historic(r):
    # Only fields actually consumed by the scientific Writer. No reconstructed control solution.
    t=np.array(r['command_torque_nm']);f=np.array(r['selected_command_force_total_n']);m=np.array(r['selected_command_moment_total_nm'])
    if not r['applied'] or r['native_steps']!=20 or r['supervisor_mode']!='TRACK' or not np.isfinite(np.r_[t,f,m]).all() or not r.get('actual_target_geometry_passed',True):raise ValueError('HISTORY')
    return Box(joint_torque_command_nm=t,force_total_n=f,moment_total_nm=m,unclipped_joint_torque_nm=t.copy(),feasible=bool(r['applied']))
if __name__=='__main__':
    p=plant();print('monitor',inspect.signature(FastMonitor));print('monitor prior',list(q0['true_physics_monitor'])[:14])
    print('current step',p.step_native)
    w=ScientificPhysicsSession(dict(plant=p));w.active_receipt_index=2010
    m=layer(p);g=Guard(p,w)
    rec=get('receipts')
    F=frames();ph=np.load(lab.A/'physical.npz')['samples']
    for k in range(6):
        z=m.current
        print('meas',k,[(i,str(getattr(z,i))[:32],str(getattr(F[k].meas,i))[:32]) for i in z.__dataclass_fields__ if not np.array_equal(getattr(z,i),getattr(F[k].meas,i))])
        w.active_receipt_index=2011+k
        p.apply_executable_command(historic(rec[k+1]))
        for h in range(20):
            p.step_native();g.physical()
            y=ph[20*k+h+1]
            if h in (0,19):print('native diff',k,h,max(abs(y-g.native[-1])),np.where(y!=g.native[-1])[0])
        m.update(p.observe())
