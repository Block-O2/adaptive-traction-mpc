"""One encoder/Jacobian read for one D5 loaded context.
No cross-event storage or STOP reuse. No change to controller gains, estimator
or admissibility. This targets the two CR12 instances on the TRACK side only.
"""
from receive_gap import *
import traction_mpc_stage5.cr12_plant as cr
def robot_bytes(r):
    m=r.model
    v=np.empty(mujoco.mj_sizeModel(m),dtype=np.uint8)
    mujoco.mj_saveModel(m,None,v)
    ids=(r.joint_ids,r.qpos_indices,r.dof_indices,r.actuator_ids)
    return (hashlib.sha256(v).hexdigest(),r.attachment_site_id,r.attachment_body_id,*(a.tobytes() for a in ids))

def share_robot(r):
    prepare_tight(r)
    # Copy only the leaf function in the already scoped loaded-context cache.
    act=r.arm.__wrapped__.__globals__
    wrap=act['build_stage5_loaded_execution_context']
    require(wrap.__module__=='tick42' and 'original' in wrap.__code__.co_freevars,'WRAPPER_CHANGED')
    old=inspect.getclosurevars(wrap).nonlocals['original']
    raw=inspect.getsource(old)
    (out/'loaded_leaf.txt').write_text(raw)
    cv=cr.SensorBoundaryStage4Plant.robot_joint_control_velocity_snapshot
    selector=cr.SensorBoundaryStage4Plant.control_feedback_velocity_snapshot
    src=inspect.getsource(cv)
    assert src.count('return snapshot')==1
    src=once(textwrap.dedent(src),'return snapshot','return snapshot, jacobian')
    gs=dict(cv.__globals__)
    exec(compile('from __future__ import annotations\n'+src,'<one fresh Jacobian>','exec'),gs)
    same_cv=gs[cv.__name__]
    vsource=selector.__globals__['ROBOT_JOINT_CUFF_JACOBIAN_VELOCITY']
    def sensor(plant,w):
        # This is the frozen sensor-only view using the one measured helper.
        if (plant is not getattr(r,'view_d5',None) or plant.translational_velocity_feedback_source!=vsource
            or type(w.control_robot_q_rad) is not np.ndarray or type(w.control_robot_dq_rad_s) is not np.ndarray
            or not compatible(w.control_robot_q_rad,w.robot_q_rad) or not compatible(w.control_robot_dq_rad_s,w.robot_dq_rad_s)):
            r.robot_miss+=1
            return plant.control_feedback_velocity_snapshot(w),None
        a=plant._measured_robot_model
        require(a is r.track_robot is plant._control_velocity_robot_model and
            a is not r.backup[1] and a.model._address==r.track_handle and a.data._address==r.track_data
            and type(plant).control_feedback_velocity_snapshot is selector
            and type(plant).robot_joint_control_velocity_snapshot is cv,'HELPER_CHANGED')
        snap,jac=same_cv(plant,w)
        if r.oracle:
            orig=selector(r.oracle_plant,w)
            require(compatible(snap,orig),'ENCODER_DIFFERENCE')
            m=r.oracle_plant._measured_robot_model
            m.set_configuration(w.robot_q_rad,w.robot_dq_rad_s)
            require(compatible(jac,m.rigid_offset_jacobian(plant.attachment_from_cuff.translation))
                and compatible(m.data.qfrc_bias,a.data.qfrc_bias),'JACOBIAN_DIFFERENCE')
            r.robot_checked+=1
        r.robot_same+=1
        return snap,jac
    t=once(raw,'control_velocity = plant.control_feedback_velocity_snapshot(measurement)',
            'control_velocity, robot_jacobian = read_once(plant,measurement)')
    i=t.index('    measured_robot_model.set_configuration(')
    j=t.index('    command_context = prepare_executable_command_context(',i)
    t=t[:i]+'    if robot_jacobian is None:\n'+textwrap.indent(t[i:j],'    ')+t[j:]
    (out/'one_live_jacobian.txt').write_text(t+'\n'+src)
    gs=dict(old.__globals__,read_once=sensor)
    exec(compile('from __future__ import annotations\n'+t,'<fresh encoder>','exec'),gs)
    fn=gs[old.__name__]
    closure=tuple(types.CellType(fn) if name=='original' else c for name,c in zip(wrap.__code__.co_freevars,wrap.__closure__))
    live=types.FunctionType(wrap.__code__,wrap.__globals__,wrap.__name__,wrap.__defaults__,closure)
    act['build_stage5_loaded_execution_context']=live
    # The cached entry is produced in the actual shadow command which
    # uses a module alias of the same build(). Install there too.
    import loaded_context_reuse
    r.bindings=loaded_context_reuse
    r.robot_same=r.robot_miss=r.robot_checked=0
    r.change=wrap,live
    if 'oracle' in sys.argv:r.mirror_robot=tier4.robot()

class InitSame:
    def boot(self,w,d):
        super().boot(w,d)
        p=self.p;r=self.resources
        a,b=p._measured_robot_model,p._control_velocity_robot_model
        x=robot_bytes(a);y=robot_bytes(b)
        require(a is not b and type(a) is type(b) is tier4.robot and x==y and
                a is not r.backup[1] and a is not r.backup[0].robot and
                not self.engine.active,'ROBOT_CONFIGURATION')
        r.helper_sha=x[0];r.track_robot=a;r.track_handle=a.model._address;r.track_data=a.data._address
        r.first_velocity=b
        if r.oracle:require(x==robot_bytes(r.mirror_robot),'ORACLE_MODEL')
    def save(self):
        super().save()
        r=self.resources
        if hasattr(r,'helper_sha'):
            store('jacobian.json',dict(signature=r.helper_sha,hits=r.robot_same,checked=r.robot_checked,other=r.robot_miss))
class SameFront(InitSame,DenseFront):pass
class SameTask(SlackTask):
    def __init__(self,loc,r):
        super().__init__(loc,r)
        p=self.frozen
        require(p._measured_robot_model is r.track_robot and p._control_velocity_robot_model is r.first_velocity and
                p is not self.actual,'VIEW_ID')
        if r.oracle:
            r.oracle_plant=copy.copy(p)
            r.oracle_plant._measured_robot_model=r.mirror_robot
        p._control_velocity_robot_model=r.track_robot
        r.view_d5=p
    def audit(self):
        r=self.resources
        require(r.robot_same>=len(self.frames) and (not r.oracle or r.robot_checked==r.robot_same),'HELPER_UNUSED')
        return super().audit()
if __name__=='__main__':slack_run(SameTask,SameFront,share_robot)
