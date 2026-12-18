import common as c
import inspect
import native_integration as n
from traction_mpc_stage5.full3d_adaptive_integration_v1 import rigid_table_reference as g
print(c.matched, c.PARAMETERS, vars(c.lim), vars(c.phases['RETURN']), c.handoff.keys(), c.trace[0].keys())
print(inspect.getsource(c.Proxy),inspect.getsource(n.schedule))
print(inspect.getsource(g.RigidTableReferenceEnvelopeV1.margins))
print(c.sch.clearance_evaluator.envelope)
for k in [0,1,55,58,60,116]:
 z=c.snapshots[k];d=z['d']
 print(k,d['initial'],d['selected'],z['s'].candidate.q_waypoint_rad,d['chosen'],d['certificate']['geometry'].keys())
 print(d['residual_measurement'])
print(c.spec.q_bounds_rad,c.spec.task_joint_velocity_limit_rad_s,c.spec.task_joint_acceleration_limit_rad_s2)
print(c.b.human_model().geometry)
print(c.handoff['epoch'])
print([x.name for x in c.src.iterdir()])
