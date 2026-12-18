"""Cross-file audit. Uses the read-only Stage 1 sources, never creates a plant."""
from search import *
from bench import summaries
from reduce import get,put
import pandas as pd
import platform,os,re,subprocess,gzip,sys,inspect,importlib.metadata as meta
import fixtures,core
from datetime import datetime,timezone,timedelta
from mathcheck import exact_jets,extrema,tail
from dataclasses import replace
def export_schedule(s):
    return dict(digest=s.digest,phase=s.candidate.phase.value,waypoint=s.candidate.q_waypoint_rad.tolist(),
            start=s.coordinates.start.tolist(),goal=s.coordinates.goal.tolist(),
            pieces=[dict(seconds=str(piece_time(p)),position=[[str(y) for y in c] for c in p.coefficients]) for p in s.plan.pieces])
def manifest():
    for k in ('D_RESULT','D_DECISIONS','D_TRACE','D_EVENTS','D_NATIVE_OWNERSHIP','D_HANDOFF'):
        SOURCES.add(arc.src/(k+'.json'))
    SOURCES.update([Path(fixtures.CONFIG_PATH),
        Path('/home/research/coding/adaptive-traction-mpc-side-studies/force_mechanism_waypoint_v3/key_traces/historical_B/summary.json'),
        R/'engineering_repair_r2_n3/runtime/controller/physical_candidate.py',
        R/'engineering_repair_r2_n3/runtime/controller/local_shank.py',
        R/'engineering_repair_r2_n3/runtime/controller/light_policy.py',
        Path('../IHEAR_STAGE0_U1_L0_REPORT_ZH.md'),Path('../audit_20261209/科研总审计.md'),
        Path('../MF-0/报告.md'),Path('../LH-0/报告.md'),Path('../dv4_optimization/dv4/REPORT_ZH.md')])
    for d in [R/('engineering_repair_'+s) for s in ('r1_2','r2_n3','r2_a5')]+[Path('../R0_engineering_review')]:
        SOURCES.update(d.glob('*.md'))
    SOURCES.update(map(Path,core.sources))
    for m in list(sys.modules.values()):
        f=getattr(m,'__file__',None)
        if f and f.endswith('.py') and ('/coding/adaptive-traction-mpc-' in f or '/MF-0/' in f):SOURCES.add(Path(f))
    ps=sorted({p.resolve() for p in SOURCES})
    put('sources',pd.DataFrame([dict(path=str(p),size=p.stat().st_size,sha256=sha(p)) for p in ps]))
    versions={p:meta.version(p) for p in ('numpy','pandas','scipy','matplotlib','mujoco','mpmath')}
    cpu=next(l for l in Path('/proc/cpuinfo').read_text().splitlines() if 'model name' in l)
    rev=subprocess.check_output(['git','-C',str(arc.R),'rev-parse','HEAD'],text=True).strip()
    save('versions.json',dict(as_of=datetime.now(timezone(timedelta(hours=8))).isoformat(),
        learning_head=rev,python=sys.version,exe=sys.executable,platform=platform.platform(),cpu=cpu,packages=versions,
        affinity=sorted(os.sched_getaffinity(0)),threads={k:os.environ[k] for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']},
        prereg_sha256=sha('预登记.md'),source_files=len(ps),reference='Stage1G ExactSchedule',model=arc.b.sequence,
        V=V,A=A,ROM=ROM,geometry_keys=keys,curvature=K,nominal_floor=FLOOR,weights=vars(arc.PARAMETERS),
        model_beta=MODEL.beta,residual_weights=FULL.W,model_geometry=vars(g),model_limit=FULL.clip))
def main():
    hist,stress,known=inputs()
    timing=get('timings');states=get('states');cand=get('candidates');choices=get('choices')
    comparisons=get('comparisons');r=get('ranks')
    assert len(timing)==11*(len(hist)+len(stress))
    fresh=timing[timing.rep>=0]
    pd.testing.assert_frame_equal(summaries(fresh),get('latency'),check_exact=False,atol=1e-10)
    assert fresh.groupby('id').size().eq(10).all() and fresh.groupby('rep').id.nunique().eq(132).all()
    assert timing.attempts.max()<=91 and timing.rechecks.max()<=9
    assert np.allclose((timing.dyn_nodes-timing.screen_nodes),0)
    assert max(abs(get('parity').error_J))<1e-8 and max(abs(get('representation').frozen_J_error))<1e-8
    assert len(states)==249 and states[states.group=='D'].matched.all()
    for col in 'AB':
        q=comparisons[(comparisons.contract==col)&comparisons.material]
        assert len(q)>=10
        assert np.isclose(1-q.J_minus_dense.sum()/q.gain.sum(),get('summary').query('contract==@col and phase=="all"').retained.item())
    base=states[states.contract=='B'].set_index('id')
    expected=choices[(choices.role=='fixed')&(choices.contract=='B')].set_index('id')
    for rep,rows in timing.groupby('rep'):
        for t in rows.itertuples():
            assert int(base.loc[t.id,'attempts'] if pd.notna(base.loc[t.id,'attempts']) else 0)==t.attempts
            assert t.success==(t.id in expected.index)
            if t.success:assert expected.loc[t.id,'digest']==t.digest
    dense_count=0
    for f in pd.read_csv(OUT/'dense.csv.gz',chunksize=25000,usecols=['id','status','J'],dtype={'id':str}):
        dense_count+=len(f)
    assert dense_count==states.dense_attempts.sum() and len(cand)==states.attempts.sum()
    assert get('postcheck').id.nunique()==len(expected)
    assert len(get('switch'))==2*len(expected)
    math=json.loads((OUT/'math.json').read_bytes())
    assert math['suffixes']==115 and math['direct']==100000
    # Terminal boundary of the movement-only interface. Zero horizon has no new packet.
    y=hist[0];end=replace(y,st=State(y.goal,[0.,0.],[0.,0.]))
    assert plan(end).packet is None
    assert plan(replace(y,st=State(y.goal,[.001,0.],[0.,0.]))).packet is None
    assert suffix(replace(hist[1],proof=None))[0] is None and suffix(replace(hist[1],elapsed=1000))[0] is None
    assert suffix(replace(hist[1],st=y.st))[0] is None
    # Independent demonstration of the missing historical common horizon.
    d=known['50']['d'];x=hist[50];u=d['selected']['u'][0]
    D=x.goal[0]-x.st.p[0]-H*(x.st.v[0]+u)/2-H**2*x.st.a[0]/12
    T=d['chosen']['duration']-H;c=3*D/T-u
    poly=tail(u,c);v=extrema(poly);a=extrema(poly.deriv()/T)
    assert 5*max(abs(c-u),c)/T>A[0]>max(map(abs,a))
    records=[]
    for x in hist+stress:
        e=plan(x,'B')
        rec=dict(id=x.id)
        if x.id in known:rec['historical']=export_schedule(known[x.id]['s'])
        if x.held:
            s,_=suffix(x);rec['inc']=export_schedule(s)
        for name,z in [('B',e)]+([('A',plan(x,'A'))] if x.group=='D' else []):
            if z.packet:
                s,origin,epoch,digest=pickle.loads(z.packet)
                exact_jets(s)
                assert agrees(s,x) and digest==s.digest
                assert digest==choices[(choices.role=='fixed')&(choices.contract==name)&(choices.id==x.id)].digest.item()
                rec[name]=dict(origin=origin,epoch=epoch,**export_schedule(s))
        records.append(rec)
    with gzip.open(OUT/'schedules.json.gz','wt') as f:json.dump(records,f)
    manifest()
    links=0
    for md in Path('.').glob('*.md'):
        for target in re.findall(r'\]\(([^)]+)\)',md.read_text()):
            if '://' not in target and target!='SHA256SUMS':
                assert Path(target).exists(),target
                links+=1
    assert len(list(Path('figures').glob('*.png')))==5
    audit=dict(agreements=len(hist),exact_suffixes=math['suffixes'],inputs=len(base),fixed_rows=len(cand),
        dense_rows=dense_count,chosen_schedules=len(expected),timed_calls=len(fresh),links=links,
        case50=dict(T=T,c=c,hip_speed=v,hip_acceleration=a,bound=5*max(abs(c-u),c)/T),
        zero_horizon_packet=False,physics_steps=0,identifier='OFF',status='verified')
    save('verified.json',audit)
    print(audit)
    paths=sorted(p for p in Path('.').rglob('*') if p.is_file() and '.mpl' not in p.parts and p.name!='SHA256SUMS')
    Path('SHA256SUMS').write_text(''.join(f'{sha(p)}  {p}\n' for p in paths))
if __name__=='__main__':main()
