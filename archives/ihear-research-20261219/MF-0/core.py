"""MF-0. No plant, controller, planner or model update is instantiated."""
from pathlib import Path
from hashlib import sha256
import sys,json,csv,os,importlib.util
import numpy as np
import pandas as pd
from traction_mpc_stage4.estimator_v2 import PlanarCuffGeometry
from traction_mpc_stage5.architecture_recovery_v2.phase3_human_waypoint import AdaptiveHumanBeliefV22
from traction_mpc_stage5.high_rom_v1 import deployable_prior
ROOT=Path.cwd().parent
AUD=ROOT/'audit_20261209'
P=lambda i:ROOT/'scratch'/('single_layer_force_mpc_v01_pilot'+str(i))
S=Path('/data/evidence/single_layer_force_mpc_v01_pilot5/S')
W=Path('/home/research/coding/adaptive-traction-mpc-side-studies/ihear_cross_patient_b_h150_v1')
F=Path('/home/research/coding/adaptive-traction-mpc-fgdw/stages')
A=ROOT/'scratch/engineering_repair_r2_a5/runtime/controller'
out=Path('data')
out.mkdir(exist_ok=True)
sources={}
def record(p,raw=None):
 p=Path(p).resolve()
 if str(p) not in sources:sources[str(p)]=sha256(raw if raw is not None else p.read_bytes()).hexdigest()
 return p
def read(p):
 b=p.read_bytes();record(p,b);return json.loads(b)
def load(p):
 import io
 b=p.read_bytes();record(p,b);return np.load(io.BytesIO(b),allow_pickle=False)
def table(name):return pd.read_csv(record(AUD/(name+'.csv')),low_memory=False)
def save(name,rows):pd.DataFrame(rows).to_csv(out/(name+'.csv'),index=False)
def manifest(name):
 save('sources_'+name,[dict(path=p,sha256=h) for p,h in sorted(sources.items())])
def path(s):return Path(str(s).replace(chr(92),'/').replace('D:/','/mnt/d/').replace('C:/','/mnt/c/'))
def key(h):return sha256(json.dumps(h,sort_keys=True).encode()).hexdigest()
def hasharr(x):return sha256(np.ascontiguousarray(x).tobytes()).hexdigest()
def mid(h):return key({k:h[k] for k in ['beta','state_residual_weights_nm','residual_limit_nm','effective_geometry']})
def model(h):
 assert not h.get('deployable_truth_consumed',False)
 geo=PlanarCuffGeometry(**{k:np.asarray(v) if isinstance(v,list) else v for k,v in h['effective_geometry'].items()})
 keys=['beta','state_residual_weights_nm','sequence','dynamics_sample_count','accepted_beta_update_count','residual_update_count','geometry_source','dynamics_source','residual_source','residual_limit_nm']
 m=AdaptiveHumanBeliefV22(geometry=geo,rom_human=deployable_prior(),**{k:np.asarray(h[k]) if isinstance(h[k],list) else h[k] for k in keys}).human_model()
 assert np.allclose([geo.plane_x_world,geo.joint_axis_world,geo.plane_z_world],np.eye(3),atol=1e-13) and abs(geo.knee_to_cuff_in_cuff_m[1])<1e-12
 return m
spec=importlib.util.spec_from_file_location('frozen_batch',record(A/'force.py'))
src=importlib.util.module_from_spec(spec);spec.loader.exec_module(src)
assert record(P(1)/'force.py').read_bytes()==(A/'force.py').read_bytes()
def scalar(m,q,v,a):
 return m.allocate_generalized_action(m.inverse_dynamics(q,v,a),q)['wrench_world']
def norm(x):return np.linalg.norm(x,axis=-1)
def fm(w):return np.column_stack([norm(w[:,:3]),norm(w[:,3:])])
def pieces(m,q,v,a):
 h,k=q.T;u,w=v.T;x,y=a.T;b=m.beta
 c,s=np.cos(k),np.sin(k)
 z=m.rom_human;d=z.soft_limit_margin_rad;t=z.soft_limit_numerical_tolerance_rad
 lo=np.maximum((np.asarray(z.q_min_rad)+d-t-q)/d,0)
 hi=np.maximum((q-np.asarray(z.q_max_rad)+d-t)/d,0)
 return dict(gravity=np.column_stack([b[3]*np.cos(h)+b[4]*np.cos(h-k),-b[4]*np.cos(h-k)]),
 spring=q*b[5:7]-b[7:9],damping=v*b[9:11],
 inertia=np.column_stack([(b[0]+2*b[2]*c)*x-(b[1]+b[2]*c)*y,b[1]*y-(b[1]+b[2]*c)*x]),
 velocity2=b[2]*s[:,None]*np.column_stack([w*w-2*u*w,u*u]),
 soft=z.soft_limit_boundary_torque_nm*(hi**3-lo**3),
 soft_v=z.soft_limit_damping_nms_rad*(hi**2*np.maximum(v,0)-lo**2*np.maximum(-v,0)),
 state=m.state_residual_nm(np.column_stack([q,v])))
def project(m,q,tau):
 f=tau.sum(axis=1)/m.geometry.thigh_length_m
 return np.column_stack([f,tau[:,1]+m.geometry.cuff_distance_m*np.cos(q[:,1])*f])
class Kernel:
 """Same axis-aligned geometry as archived inputs. No orthogonal force."""
 def __init__(self,m):
  self.m=m;g=m.geometry;z=m.rom_human
  self.L=g.thigh_length_m;self.r=g.cuff_distance_m;self.b=m.beta
  self.lb=np.asarray(z.q_min_rad);self.ub=np.asarray(z.q_max_rad)
  self.d=z.soft_limit_margin_rad;t=z.soft_limit_numerical_tolerance_rad
  self.lo=self.lb+self.d-t;self.hi=self.ub-self.d+t
  self.ks=z.soft_limit_boundary_torque_nm;self.ds=z.soft_limit_damping_nms_rad
  self.W=m.residual_weights_nm;self.clip=m.residual_limit_nm
 def calc(self,kind,q,v,a,res=None):
  h,k=q.T;b=self.b;c=np.cos(k);ch=np.cos(h)
  total=b[3]*ch;tk=-b[4]*np.cos(h-k)
  if kind!='G0':
   lo=np.maximum((self.lo-q)/self.d,0);hi=np.maximum((q-self.hi)/self.d,0)
   R=2*(q-self.lb)/(self.ub-self.lb)-1
   y=R@self.W[:,1:3].T+self.W[:,0]
   passive=q*b[5:7]-b[7:9]+self.ks*(hi**3-lo**3)
   if kind!='L0':
    u,w=v.T;y+=(v/(1+np.abs(v)))@self.W[:,3:].T
    passive+=v*b[9:11]+self.ds*(hi**2*np.maximum(v,0)-lo**2*np.maximum(-v,0))
    s=b[2]*np.sin(k);total+=s*(u-w)**2;tk+=s*u*u
    if kind!='L1':
     x,z=a.T;total+=(b[0]-b[1])*x+b[2]*c*(x-z);tk+=b[1]*(z-x)-b[2]*c*x
   passive+=np.clip(y,-self.clip,self.clip)
   total+=passive[:,0]+passive[:,1];tk+=passive[:,1]
  f=total/self.L
  out=np.zeros((len(q),6));out[:,0]=-np.sin(h)*f;out[:,2]=ch*f;out[:,4]=tk+self.r*c*f
  if kind=='M0':out+=res
  return out
KINDS=['G0','L0','L1','Full']
def scores(m,q,v,a):
 K=Kernel(m)
 return {k:K.calc(k,q,v,a) for k in KINDS}
def direction(d,p):
 return .5 if abs(p)<1e-8 else float(d*p>0)
def win(d,p):
 hit=direction(d,p)
 return hit,abs(d)*(1-hit)
def archive():
 H={};phys={};names={}
 for i in range(9):
  x=read(S/'B'/f'B_sci_{i}'/'native/summary.json')
  j='S'+str(i);H[j]=x['commissioning']['handoff_belief']
  phys[j]=x['qualification']['hidden_case_evaluation_only']['physical']
  names[j]=x['qualification']['case_key']
  assert mid(H[j])==mid(read(S/'runs'/f'sci_fixed_C2_{i}'/'belief.json'))
 for c in read(W/'VIRTUAL_PATIENT_COHORT.json')['patients']:
  j=c['patient_id'];phys[j]=c['physical'];names[j]=c['label']
  assert sha256(record(W/c['case_path']).read_bytes()).hexdigest()==c['case_sha256']
  H[j]=read(W/'source/results'/(j+'_B')/'summary.json')['commissioning']['handoff_belief']
 return H,phys,names
if __name__=='__main__':
 H,phys,names=archive()
 print([(i,names[i],mid(h)[:6],key(phys[i])[:6]) for i,h in H.items()])
 m=model(H['S0']);q=np.ones((1,2));print(scalar(m,*[q[0]]*3),Kernel(m).calc('Full',q,q,q))

