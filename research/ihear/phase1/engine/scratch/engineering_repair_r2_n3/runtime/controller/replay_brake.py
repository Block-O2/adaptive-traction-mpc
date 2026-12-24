"""Offline reproduction of first brake jets and mechanics on real nominal TASK samples."""
from baseline import *
from light_packet import brake,jerk_piece,schedule,samples,DT
from control import jets
from fixtures import native_context,PlanarCuffGeometry,AdaptiveHumanBeliefV22
from traction_mpc_stage5.architecture_recovery_v2.phase3_human_waypoint import AdaptiveMechanicsScreenV22
from traction_mpc_stage5.loaded_supervisor import Stage5LoadedTrackBrakeSupervisor
from force import wrench_batch
from types import SimpleNamespace as NS
from dataclasses import replace
from traction_mpc_stage5.task import TaskPhase
p=P/'runs/off0';h=read(p/'belief.json');b,s,sch,lim=native_context()
g=PlanarCuffGeometry(**{k:np.asarray(v) if isinstance(v,list) else v for k,v in h['effective_geometry'].items()})
keys=['sequence','dynamics_sample_count','accepted_beta_update_count','residual_update_count','geometry_source','dynamics_source','residual_source','residual_limit_nm']
b=replace(b,geometry=g,beta=np.array(h['beta']),state_residual_weights_nm=np.array(h['state_residual_weights_nm']),**{k:h[k] for k in keys})
m=b.human_model();tr=read(p/'D_TRACE.json');d=read(p/'D_DECISIONS.json')
lookup={z['time_s']:z for z in tr}
diff=[];bc=[];sup=Stage5LoadedTrackBrakeSupervisor()
def compare(x,normal):
    stop=brake(x,lim,normal.candidate)
    for sh in (normal,stop):
        pt=samples(sh);w=wrench_batch(m,pt[:,0],pt[:,1],pt[:,2])
        orig=AdaptiveMechanicsScreenV22().evaluate(b,sh.candidate,sh)
        diff.append([abs(max(np.linalg.norm(w[:,:3],axis=1))-orig['peak_force_n']),abs(max(np.linalg.norm(w[:,3:],axis=1))-orig['peak_moment_nm'])])
    sup._reference_dq_rad_s=x.dq_rad_s;sup._reference_ddq_rad_s2=x.ddq_rad_s2
    rates=list(sup.config.braking_rates_per_s)
    direct=[sup._braking_acceleration(k).tolist() for k in rates]
    y=stop.sample(0);end=stop.sample(stop.duration_s)
    bc.append(dict(v=x.dq_rad_s.tolist(),a=x.ddq_rad_s2.tolist(),rates=rates,direct=direct,direct_gap=min(np.max(abs(np.array(z)-x.ddq_rad_s2)) for z in direct),C2=max(np.max(abs(getattr(y,k)-getattr(x,k))) for k in ('q_rad','dq_rad_s','ddq_rad_s2')),terminal_v=end.dq_rad_s.tolist(),terminal_a=end.ddq_rad_s2.tolist(),duration=stop.duration_s))
cs=[r for r in d if r.get('selected') is not None]
for r in cs[::max(1,len(cs)//20)]:
    row=lookup[r['time_s']];x=NS(q_rad=np.array(row['reference_q_rad']),dq_rad_s=np.array(row['reference_dq_rad_s']),ddq_rad_s2=np.array(row['reference_ddq_rad_s2']))
    phase=TaskPhase(r['phase']);cand=rt._candidate('test',phase,x.q_rad,x.dq_rad_s,s);n=schedule([jerk_piece(x,r['selected'])],cand);compare(x,n)
for a in ([0.,0.],[.3,-.4]):
    x=NS(q_rad=np.ones(2),dq_rad_s=np.zeros(2),ddq_rad_s2=np.array(a))
    compare(x,schedule([jerk_piece(x,np.zeros(2))],cand))
assert np.max(diff)<1e-8 and max(z['C2'] for z in bc)<=1e-10 and all(not any(z['terminal_v']+z['terminal_a']) for z in bc)
(P.parent/'brake_parity.json').write_text(json.dumps(rt._jsonable(dict(schedules=len(diff),max_diff=np.max(diff,axis=0),cases=bc)),indent=1))
