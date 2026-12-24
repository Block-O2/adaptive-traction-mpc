"""The static controller rule has no plant, initializer, patient or log input."""
from dataclasses import replace
import numpy as np

def from_load(prior,start,interface,arm):
    assert prior.sequence==0 and not prior.dynamics_sample_count and not prior.deployable_truth_consumed
    assert arm in ('support','fixed','geometry','gravity')
    g=prior.geometry
    # A single measured effective reach. Use the *prescribed* target as a
    # kinematic anchor, retain nominal segment ratios. Transverse error is a
    # constant session registration offset, not a second length estimate.
    p=interface.human_position_world_m
    r=g.cuff_pose(start).translation-g.origin_world_m
    l=float((p-g.origin_world_m)@r/(r@r))
    offset=p-(g.origin_world_m+l*r)
    fitted=replace(g,thigh_length_m=g.thigh_length_m*l,knee_to_cuff_in_cuff_m=g.knee_to_cuff_in_cuff_m*l,
                      hip_plane_m=np.array([g.plane_x_world@offset,g.plane_z_world@offset]))
    tau=fitted.generalized_input_from_wrench(start,interface.measured_force_world_n,interface.measured_moment_world_nm)
    # One common loading factor. Start coincides with the prior rest angles,
    # with zero nominal passive and soft-limit torque. Inertias are propagated
    # by the standard shape prior, never measured or fitted independently.
    assert np.allclose(start,prior.rom_human.q_rest_rad,atol=1e-12,rtol=0)
    static=prior.human_model().inverse_dynamics(start,np.zeros(2),np.zeros(2))*l
    mu=float((tau@static)/(static@static))
    if not (np.isfinite(np.r_[tau,l,mu,offset]).all() and mu>0 and l>0):
        raise ValueError('INVALID_STATIC_SUPPORT')
    b=prior.beta.copy()
    if arm=='support':
        b[:3]*=mu*l*l
        b[3:5]*=mu*l
    elif arm=='gravity':
        # Independent audit: use only the two load equations at the prescribed
        # rest pose. Keep independent inertia a,b at prior (HI3-A convention).
        b[3]=tau.sum()/np.cos(start[0])
        b[4]=-tau[1]/np.cos(start[0]-start[1])
        b[2]=fitted.thigh_length_m*b[4]/prior.rom_human.gravity_m_s2
        for c in (1.,np.cos(prior.rom_human.q_max_rad[1])):
            M=np.array([[b[0]+2*c*b[2],-b[1]-c*b[2]],[-b[1]-c*b[2],b[1]]])
            if np.linalg.eigvalsh(M)[0]<.03:raise ValueError('INERTIA_DOMAIN')
    version=replace(prior,geometry=fitted if arm!='fixed' else g,beta=b,sequence=1,
        geometry_source='ONLINE_ESTIMATED' if arm!='fixed' else 'FIXED_NOMINAL',
        dynamics_source='ONLINE_ESTIMATED' if arm in ('support','gravity') else 'FIXED_NOMINAL',residual_source='FIXED_NOMINAL')
    return version,dict(reach=l,offset=offset,tau=tau,standard=static/l,loading=mu,unexplained=tau-mu*static,
                standard_unscaled_error=tau-static/l,arm=arm,source_s=interface.sample_timestamp_s,
                wrench=np.r_[interface.measured_force_world_n,interface.measured_moment_world_nm],
                measured_position=p,measured_rotation=interface.human_rotation_world)
