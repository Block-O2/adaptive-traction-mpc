"""Secondary physical decomposition, existing point envelopes and audit joins."""
from core import *
from traction_mpc_stage5.full3d_adaptive_integration_v1.rigid_table_reference import RigidTableReferenceEnvelopeV1
get=lambda n:pd.read_csv(out/(n+'.csv'))
fields=np.load(out/'fields.npz')
Q=fields['degrees'];q=np.radians(Q.reshape(-1,2))
masks={};geom=[]
f0=norm(fields['S0_L0'][:,:,:2])
def grad(f):return np.array(np.gradient(f,np.deg2rad(.5),edge_order=2))
def pref(f):
 g=grad(f)
 return (115*g[0]-110*g[1])/np.hypot(115,110)
for r in get('models').itertuples():
 if r.case!=r.canonical:continue
 m=model(json.loads(r.belief))
 env=RigidTableReferenceEnvelopeV1(m.geometry)
 margins=env.margins(q)
 z=np.min(np.stack(list(margins.values())),axis=0).reshape(f0.shape)
 good=z>=0;masks[r.case]=good
 both=good&masks['S0']
 f=norm(fields[r.case+'_L0'][:,:,:2]);c=(f[both]*f0[both]).sum()/(f0[both]**2).sum()
 proj=pref(f);base=pref(f0)
 support=both&(abs(proj)>1)&(abs(base)>1)
 geom.append(dict(case=r.case,nonnegative=good.mean(),xor_nominal=(good^masks['S0']).mean(),common=both.mean(),nrmse_common=norm(f[both]-c*f0[both])/norm(f[both]),low10_nonnegative=good[f<=np.percentile(f,10)].mean(),oppose=(proj[support]*base[support]<0).mean(),support=support.mean(),out_grad_p05=np.percentile(proj[good],5),out_grad_p95=np.percentile(proj[good],95)))
save('point_geometry',geom);np.savez_compressed(out/'point_masks.npz',**masks)
print(pd.DataFrame(geom).round(4).to_string(index=False))
p=get('phase');motion=get('motion')
rows=[]
for phase in ['OUTBOUND','HOLD','RETURN','MOVE','TASK']:
 t=p[p.phase==phase]
 v=t[t.channel=='native'].set_index('id')
 for k,y in t.groupby('channel'):
  x=y.set_index('id');u=v.loc[x.index]
  rows.append(dict(phase=phase,channel=k,n=len(y),meanF=x.F.mean(),meanJF=x.JF.mean(),mae_avg_F=abs(x.F-u.F).mean(),mae_JF=abs(x.JF-u.JF).mean(),mae_series=x.maeF.mean(),meanM=x.M.mean(),meanJM=x.JM.mean(),mae_JM=abs(x.JM-u.JM).mean(),mae_series_M=x.maeM.mean()))
save('by_phase',rows)
t=p[p.phase=='TASK'].pivot(index='id',columns='channel',values='JF')
print('JF difference |L1-L0|, |Full-L1|',[(v.abs().median(),v.abs().max()) for v in [t.actual_L1-t.actual_L0,t.actual_Full-t.actual_L1]])
comp=get('components').groupby(['output','component']).agg({'rms':['median','max'],'min':'min','max':'max','abs95':'median','grad_q_95':'median','grad_v_95':'median','grad_a_95':'median'})
comp.to_csv(out/'component_summary.csv')
print(comp.round(4).to_string())
s=get('signals')
# Exact telescoping of norms along each saved response, not causal mediation
a=get('deltas')
for u,prefix,base,filename in [(s,'','native','branch_explanation'),(a,'actual_','native_F','task_explanation')]:
 suffix='' if prefix=='' else '_F'
 u['configuration']=u[prefix+'L0'+suffix]
 u['velocity_increment']=u[prefix+'L1'+suffix]-u.configuration
 u['acc_increment']=u[prefix+'Full'+suffix]-u[prefix+'L1'+suffix]
 u['unexplained']=u[base]-u[prefix+'Full'+suffix]
 assert np.max(abs(u[base]-u[['configuration','velocity_increment','acc_increment','unexplained']].sum(axis=1)))<1e-8
 save(filename,u)
x=get('fork_pairs');x=x[x.family.isin(['forks','grid_forks'])&x.model.isin(KINDS)]
y=x.pivot(index=['group','root','base','arm','case','ms','delta'],columns='model',values='pred').reset_index()
y=y[abs(y.delta)>=.05].copy()
y['L0_wrong_L1_right']=(y.L0*y.delta<0)&(y.L1*y.delta>0)
y['L1_wrong_Full_right']=(y.L1*y.delta<0)&(y.Full*y.delta>0)
y['L0_wrong_Full_right']=(y.L0*y.delta<0)&(y.Full*y.delta>0)
save('branch_transitions',y)
print(y.groupby('ms')[['L0_wrong_L1_right','L1_wrong_Full_right','L0_wrong_Full_right']].sum())
print('arm deltas',s[s.family=='forks'].groupby(['compare','ms'])[['native','L0','L1','Full','native_M']].mean().round(4))
print('max parity',get('parity')[['scalar_max','batch_max']].max())
print('identity, count',get('runs').audit_diff.abs().max(),get('runs').audit_diff.count())
print('first-action jet err',get('fork_checks').jet_max.max())
print('geometry components',list(margins))
manifest('diag')

