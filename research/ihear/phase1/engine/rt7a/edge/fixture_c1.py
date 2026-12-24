"""Plant side only. Output the loaded plant and its actual, measured actuator support.
No solver state, case label or truth fields in the controller data contract."""
import json, hashlib
from pathlib import Path
from dataclasses import replace
import numpy as np
from common import lab, rt, require, out, store, Box, mujoco
from traction_mpc_stage5.fresh_qualification_v1.scenario import hidden_plant
from traction_mpc_stage4.measurement import CausalMeasurementLayer,MeasurementCase
from traction_mpc_stage4.estimator_v2 import nominal_base_parameters
from traction_mpc_stage5.full3d_adaptive_integration_v1.startup_alignment import tool_increment_certificate

def config():
    cfg=json.loads((Path(rt.__file__).resolve().parents[3]/'configs/full3d_adaptive_integration_v1/development_v1_1.json').read_bytes())
    cfg['human_hard_rom_deg']=[[0.,125.],[0.,125.]]
    return cfg

def instantiate(person,scale=1.,legacy=False):
    from c2_inputs import build_physical
    original=person
    if not person.startswith('P'):person='P00'
    root=Path('../ihear_cross_patient_b_h150_v1')
    reg=json.loads((root/'VIRTUAL_PATIENT_COHORT.json').read_bytes())['patients'][int(person[1:])]
    raw=(root/reg['case_path']).read_bytes()
    assert reg['patient_id']==person and hashlib.sha256(raw).hexdigest()==reg['case_sha256']
    case=json.loads(raw)
    assert case==json.loads(Path('../iHEAR-XH5/models',person,'qualification_case.json').read_bytes())
    assert dict(case,physical=lab.case['case']['physical'])==lab.case['case']
    case=build_physical(case,original)
    human,geo,spec,_=hidden_plant(case)
    q=np.array(spec.start_return_target_rad)
    assert rt._jsonable(spec)==rt._jsonable(lab.spec)
    if legacy:
        d=rt._initialize_loaded_runtime('full3d_adaptive_v1',q,spec=spec,physical_human=human,physical_geometry=geo,
            control_human=rt.high_rom_deployable_prior(),startup_execution_pose_alignment=True,exact_cached_plant=True)
        p=d['plant']
        p.observe()
        return p,d['last_command']
    p=rt.CachedStage5CR12SensorBoundaryPlant(human,geometry=geo)
    p.reset(q)
    geometry=replace(rt.nominal_control_geometry(),origin_world_m=geo.world_from_human.translation.copy(),
        thigh_length_m=human.thigh_length_m,knee_to_cuff_in_cuff_m=np.array([human.sleeve_center_m,0.]))
    beta=nominal_base_parameters(human)
    model=p.model
    seg=[model.body(n).id for n in ('hip','shank')]
    store('evaluation.json',dict(physical=case['physical'],beta=beta.copy(),mass=model.body_mass[seg],
       com=model.body_ipos[seg,0],inertia=model.body_inertia[seg,1],rest=model.qpos_spring[:2],
       stiffness=model.jnt_stiffness[:2],damping=model.dof_damping[:2],
       H=np.r_[geo.world_from_human.translation[[0,2]],human.thigh_length_m,human.sleeve_center_m],
       shank=human.shank_length_m,robot_limits=model.jnt_range[p.robot_joint_ids]))
    # Perturbation changes only the assembled cuff deformation and the existing
    # support preload. Never change the simulated body, stiffness or gravity.
    beta[3:5]*=scale
    m=replace(rt.nominal_control_model(),geometry=geometry,beta=beta,rom_human=human)
    eq=rt.solve_loaded_hold_equilibrium(spec,m,rt.default_engineering_cuff_allocator(),target_q_rad=q)
    base=geo.world_from_base.inverse().compose(eq.robot_cuff_pose_world.compose(geo.end_effector_from_cuff.inverse()))
    rq=rt.solve_cr12_stage5_ik(p._ik_robot,base,previous_q_rad=p.data.qpos[p.robot_qpos_indices].copy())
    p.data.qpos[p.robot_qpos_indices]=rq
    p.neutral_robot_q=rq.copy()
    # Actual support at the robot site from the transducer. No desired wrench
    # forwarded from the equilibrium solver. Rebase the moment exactly once.
    t=p.observe()
    y=CausalMeasurementLayer(MeasurementCase(name='full3d_adaptive_v1',update_rate_hz=200.,latency_s=0.),t).current
    f=y.cuff_force_vector_n
    iface=rt.InterfaceAwareHumanStateObserver().update(y,rt.nominal_control_model(lab.human),human_model_version='population_prior_v1')[1]
    couple=y.cuff_moment_vector_nm-np.cross(y.attachment_position_m-iface.human_position_world_m,f)
    c=p.preview_measured_executable_command(y,y.attachment_position_m,np.zeros(3),y.attachment_rotation_matrix,
                                            np.zeros(3),np.r_[f,couple])
    require(c.feasible and np.array_equal(c.unclipped_joint_torque_nm,c.joint_torque_command_nm),'SUPPORT_SATURATION')
    require(tool_increment_certificate(eq.robot_cuff_pose_world,eq.robot_cuff_pose_world)['feasible'],'SUPPORT_GEOMETRY')
    p.apply_executable_command(c)
    p.observe()
    store('assembly.json',dict(q=p.data.qpos,v=p.data.qvel,acc=p.data.qacc,
        residual=p.data.qfrc_bias-p.data.qfrc_passive-p.data.qfrc_actuator-p.data.qfrc_applied,
        wrench=p._interface_value.human_wrench_world,contacts=p.data.ncon,weld=int(p.data.eq_active[p.weld_id]),
        torque=c.joint_torque_command_nm))
    assert not np.any(p.data.eq_active) and p.data.ncon==0 and not np.any(p.data.xfrc_applied)
    assert np.array_equal(p.data.qpos[p.human_qpos_indices],q) and not p.data.time and not np.any(p.data.qvel)
    return p,c

def physical_guard(p,c):
    g=lab.pred.ScientificGuard.__new__(lab.pred.ScientificGuard)
    g.wall=Box(active_receipt_index=0,applied_commands=[dict(command_torque_nm=c.joint_torque_command_nm)])
    g.plant=p;g.spec=lab.spec;g.config=config();g.runtime={}
    g.tx=Box(revoked=False);g.failure=None;g.native=[]
    g.ids=[p.model.geom(n).id for n in g.parts]
    g.size=p.model.geom_size[g.ids,:2]
    g.capsules=p.model.geom_type[g.ids]==mujoco.mjtGeom.mjGEOM_CAPSULE
    return g

def examine(person,legacy,scale):
    from native_lane import NativeWatch
    p,c=instantiate(person,scale,legacy)
    g=physical_guard(p,c)
    w=NativeWatch(g,fun,4001)
    d=p.data
    z=d.qpos.copy()
    init=p._interface_value
    res=d.qfrc_bias-d.qfrc_passive-d.qfrc_actuator-d.qfrc_applied
    info=dict(person=person,legacy=legacy,scale=scale,initial_q=z,ctrl=d.ctrl.copy(),qacc=d.qacc.copy(),
        residual_Nm=res.copy(),wrench=init.human_wrench_world,deflection=init.displacement_human_m,
        rotation=init.rotation_error_human_rad,contact=d.ncon,weld=int(d.eq_active[p.weld_id]),
        external=float(np.linalg.norm(d.xfrc_applied)),torque_ratio=max(abs(d.ctrl[p.actuator_ids]/p.torque_limits_nm)))
    try:
        w.check()
        # Open-loop release. Constant motor ZOH with no feedback or state reset.
        for k in range(4000):
            p.step_native()
            w.check()
    except RuntimeError:
        if not g.failure:raise
    a=np.array(g.native)
    assert np.all(a[:,7:13]==a[0,7:13]) and abs(d.time-(len(a)-1)*.00025)<1.e-10
    info.update(status=g.failure or 'PASS',steps=len(a)-1,first=a[1,29:31] if len(a)>1 else None,
         max_human_deg=np.max(np.abs(np.degrees(a[:,25:27]-a[0,25:27])),axis=0),
         max_robot_deg=np.max(np.abs(np.degrees(a[:,13:19]-a[0,13:19])),axis=0),
         max_human_acc=np.max(abs(a[:,29:31]),axis=0),min_gap_mm=np.min(a[:,2:7])*1000)
    print(person,legacy,scale,info['status'],len(a)-1,'res',res,'acc',info['qacc'],'delta',info['max_human_deg'])
    np.savez_compressed(out/f'{person}_{"legacy" if legacy else scale}.npz',data=a)
    return info

if __name__=='__main__':
    from native_lane import build_watch
    fun=build_watch()
    rows=[]
    for old,scale in [(True,1.),(False,1.),(False,.98),(False,1.02)]:
        for i in (range(5) if scale==1 else [1,4]):
            rows.append(examine(f'P0{i}',old,scale))
            store('release.json',rows)
