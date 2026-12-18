"""B2. One fixed-size fused entry. Same inputs, same solve order and safety filter."""
from final6 import *
import load7
base_prepare=le.prepare_executable_command_context
registered=(3000.,140.,120.,12.,12.,3.,1.e-4,200.,200.,1.e-9,.005)
hits=[0,0]
def prepared(**kw):
    g=kw.get('gains',ex.DEFAULT_LOW_LEVEL_COMMAND_GAINS)
    if (type(g) is not ex.LowLevelCommandGains or tuple(vars(g).values())!=registered
        or not all(type(v) is float for v in vars(g).values())):
        return base_prepare(**kw)
    j=kw['robot_attachment_jacobian'];bias=kw['bias_torque_nm'];limit=kw['torque_limits_nm']
    terms=load7.build(kw['attachment_position_m'],kw['attachment_velocity_m_s'],kw['attachment_angular_velocity_rad_s'],
        kw['robot_q_rad'],kw['robot_dq_rad_s'],kw['neutral_robot_q_rad'],kw['target_position_m'],
        kw['target_velocity_m_s'],kw['target_angular_velocity_rad_s'],j,bias,limit)
    if terms is None:
        hits[1]+=1
        return base_prepare(**kw)
    hits[0]+=1
    moment=g.orientation_nm_per_rad*ex._rotation_error(kw['target_rotation_matrix'],kw['attachment_rotation_matrix'])
    inv=j.T@np.linalg.inv(j@j.T+g.cartesian_damping*np.eye(6))
    null=np.eye(6)-inv@j
    return ex.PreparedExecutableCommandContext(*terms[:7],moment,terms[7],j.copy(),bias+null.T@terms[8],limit.copy(),g)
def apply_arm(i):
    switch(5 if i else 0)
    le.prepare_executable_command_context=prepared if i in (7,8) else base_prepare
