"""Verify the scoped study. No worktree writes outside MF-0."""
from core import *
import re,subprocess
from datetime import datetime,timezone,timedelta
get=lambda n:pd.read_csv(out/(n+'.csv'))
S3=F/'stage3_full3d/src/traction_mpc_stage3'
S4=F/'stage4_adaptive_control/src/traction_mpc_stage4'
S5=F/'stage5_personalized_motion_learning/src/traction_mpc_stage5'
L=W.parents[1]/'adaptive-traction-mpc-learning/research/local_studies'
for p in [S3/'human.py',S3/'spring_damper_interface.py',S3/'coupled.py',S4/'estimator_v2.py',S4/'cuff_allocator.py',
          S5/'human.py',S5/'high_rom_v1.py',S5/'architecture_recovery_v2/functional_benchmark.py',
          S5/'architecture_recovery_v2/phase3_human_waypoint.py',
          L/'ihear_lab_stage1d_v1/wrench_proxy.py',L/'ihear_lab_stage1g_v1/joint_decision.py',
          L/'ihear_lab_stage1e_v1/fixtures.py',L/'ihear_lab_stage1h_v1/FINAL_REPORT_ZH.md',L/'ihear_lab_stage1m_v1/FINAL_REPORT_ZH.md',
          P(5)/'S/controller/light_drive.py',P(5)/'Scross/fork5.py',P(5)/'S4probe/fork5.py',
          P(2)/'metrics.py',P('2_1')/'physical.py',P(3)/'rank_fork.py',P('3_1')/'fork_study.py',
          A/'light_policy.py',A/'r1_motion.py',AUD/'reduce_archive.py',ROOT/'R0_engineering_review/freeze_manifest.json']:
 record(p)
for name in ['fast_interface','fast_plant','runtime','rigid_table_reference']:
 record(S5/'full3d_adaptive_integration_v1'/(name+'.py'))
for folder in [AUD,ROOT/'R0_engineering_review',*(P(k) for k in [1,2,'2_1',3,'3_1',4,'4_1','4_2','4_3','4_4',5]),*(ROOT/'scratch'/('engineering_repair_'+s) for s in ['r1','r1_2','r2_n3','r2_a5'])]:
 for p in folder.glob('*.md'):record(p)
manifest('code')
def head(p):return subprocess.check_output(['git','-C',str(p),'rev-parse','HEAD'],text=True).strip()
files=pd.concat([pd.read_csv(p) for p in sorted(out.glob('sources_*.csv'))]).drop_duplicates()
assert not files.path.duplicated().any()
files.sort_values('path').to_csv(out/'input_manifest.csv',index=False)
def sha(p):return sha256(Path(p).read_bytes()).hexdigest()
assert sha('预登记.md')=='b707a204636f069a9b76bd972b29b2037e011630a250b6b3d331f401a0639dc8'
for r in files.itertuples():
 assert Path(r.path).is_file(),r.path
 if not str(r.path).startswith(str(Path.cwd())+'/'):assert sha(r.path)==r.sha256,r.path
r=get('runs');a=get('phase');l=get('links')
assert len(r)==103 and r.id.nunique()==94 and len(l)==75 and len(l.drop_duplicates(['base','arm']))==68
canonical=r.drop_duplicates('id')
assert canonical.audit_diff.notna().all() and max(abs(canonical.audit_diff))<1e-6
orig=pd.concat([table('phase_win'),table('phase_linux')])
orig={str(path(x.run)):x.JF for x in orig[orig.phase=='TASK'].itertuples()}
current=a[(a.phase=='TASK')&(a.channel=='native')].set_index('id').JF
assert max(abs(orig[x.path]-current[x.id]) for x in r.itertuples())<1e-6
assert len(get('task_exceptions'))==0
for k in ['T','JF','JM']:
 z=a.pivot(index=['id','channel'],columns='phase',values=k)
 assert np.max(abs(z.OUTBOUND+z.RETURN-z.MOVE))<1e-7
 assert np.max(abs(z.MOVE+z.HOLD-z.TASK))<1e-7
assert get('parity')[['scalar_max','batch_max']].max().max()<1e-8
x=get('fork_windows');h=x[x.ms==500]
assert len(h)==535 and h.root.nunique()==82
assert h[h.family.isin(['forks','grid_forks'])].root.nunique()==67
assert len(get('fork_exclusions'))==30 and set(get('fork_exclusions').reason)=={'initial node only'}
assert get('fork_checks').jet_max.max()<1e-8
e=get('signals');g=table('Pilot5_effect_pairs').rename(columns={'parent_hash':'root'})
for n in [50,100,250,500]:
 a1=e[(e.family=='effects')&(e.ms==n)].set_index('root').native
 b1=g.set_index('root')['delta_F_'+str(n/1000)]
 assert len(a1)==len(b1)==15 and set(a1.index)==set(b1.index)
 assert max(abs(a1-b1))<1e-6
p=get('timing')
assert len(p)==41
for row in p.itertuples():
 assert 0<row.median_us<=row.p95_us<=row.p99_us<=row.max_us
summary=dict(checked_at=datetime.now(timezone(timedelta(hours=8))).isoformat(),sources=len(files),fgdw=head(F),learning=head(L),pre_registration=sha('预登记.md'),tasks=94,links=68,physical_models=get('models').model.nunique(),max_audit_JF_error=r.audit_diff.abs().max(),max_jet_error=get('fork_checks').jet_max.max(),contracts='phase sums, hashes, allocator parity, fork identity, effect deltas, timing quantiles passed')
if Path('报告.md').exists():
 for p in Path('.').glob('*.md'):
  for u in re.findall(r'\]\(([^)]+)\)',p.read_text()):
   if '://' not in u:assert Path(u.split('#')[0]).exists(),(p,u)
(out/'verified.json').write_text(json.dumps(summary,indent=2))
paths=sorted(p for p in Path('.').rglob('*') if p.is_file() and p.parts[0] not in ['.mpl','__pycache__'] and p.name!='SHA256SUMS')
Path('SHA256SUMS').write_text(''.join(sha(p)+'  '+str(p)+'\n' for p in paths))
print(summary)

