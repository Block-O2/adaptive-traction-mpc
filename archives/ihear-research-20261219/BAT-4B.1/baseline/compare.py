"""Pilot 5 dense metrics, frozen 3.1 noninferiority, archived B with native states."""
from evidence import source_for
import sys,os,json,csv,hashlib,gzip,shutil,ast
from pathlib import Path
import numpy as np
from collections import Counter
import importlib.util
from scipy.signal import savgol_filter
out=Path(os.environ['CL_RUN'])
base=Path('../scratch/single_layer_force_mpc_v01_pilot3_1').resolve()
p5=base.with_name('single_layer_force_mpc_v01_pilot5')
archive=Path('/data/evidence/single_layer_force_mpc_v01_pilot5')
def read(p):return json.loads(Path(p).read_bytes())
def dump(p,v):
    (out/p).write_text(json.dumps(ec.clean(v),ensure_ascii=False,allow_nan=False))
def extract(p,names):
    tree=ast.parse(p.read_text())
    f=[x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name in names]
    assert len(f)==len(names)
    exec(compile(ast.Module(body=f,type_ignores=[]),str(p),'exec'),globals())
def tab(p,rows):
    with open(out/p,'w') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for d in rows for k in d)));w.writeheader();w.writerows(rows)
source=base/'source_archive/ihear_history_to_next_trial_learning_v1/code/explore_common.py'
s=importlib.util.spec_from_file_location('frozen_motion_eval',source)
ec=importlib.util.module_from_spec(s);s.loader.exec_module(ec)
ec.S=base.parents[1]/'ihear_cross_patient_b_h150_v1'
extract(base/'inspect_logs.py',['artifact'])
extract(base/'noninferiority.py',['states','profile'])
extract(p5/'physical5.py',['norm','metrics'])
def compatible(e,tag):
    src=source_for(tag);p=out/tag;p.mkdir()
    q=source_for(e)/tag
    shutil.copytree(q/'scoring',p/'scoring')
    shutil.copyfile(src/'D_TRACE.json',p/'D_TRACE.json')
    # Supervision is reported from real activated reviews only. No fake MPC
    # decisions, idles or coordinations are inserted. Use only physical fields.
    plans=[]
    with open(src/'plans.csv') as f:
        for z in csv.DictReader(f):plans.append(dict(z,mode=z['kind']))
    dump(tag+'/plans.json',plans)
    x=np.load(src/'physical.npy')
    d=np.column_stack((x[:,0],x[:,31:37],x[:,25:31],x[:,1]))
    np.save(p/'dense.npy',d)
    return p
def main():
    inputs=[source,base/'noninferiority.py',base/'inspect_logs.py',p5/'physical5.py',ec.S/'MOTION_ACCEPTANCE_PROTOCOL.json']
    cases=[('B_S',archive/'S/B/B_sci_0',True),('B_E',archive/'E/B/host_B_0_1',True),
           ('P5_C3',archive/'S/runs/sci_full_C3_0',False),
           ('D0',Path('../BAT-3C.2/evidence/D0/runs/B'),False),
           ('D5',Path('../BAT-3C.2/evidence/D5b/runs/B'),False)]
    for x in sys.argv[1:]:
        e,name=x.split('/')
        cases.append((name,compatible(e,name),False))
    summary=[];outputs={};diff=[];stages=[];motion=[]
    for tag,p,b in cases:
        sc=read(p/'scoring/score.json')
        assert sc['registered_case_sha256']=='d9f4d636b98db5792cf4b50915f4509bf2274c1c80764d6d8629bf22e3ae9b96'
        assert sc['status']=='COMPLETE' and sc['case_hash_valid']
        d=np.load(p/'dense.npy')
        assert np.max(abs(np.diff(d[:,0])-.00025))<1e-10
        a=metrics(p,b);r=profile(p,b)
        print(tag,len(d),a['I'],a['T'],a['age'],a['quality'])
        outputs[tag]=r;dump('profile_'+tag+'.json',r)
        inputs+=[p/'scoring/score.json',p/'dense.npy',p/('native/trace.npz' if b else 'D_TRACE.json')]
        if b:inputs+=[p/'native/runtime_artifacts.json.gz']
        t=d[:,0];T=t[-1]-t[0];M=norm(d[:,4:7])
        summary.append(dict(tag=tag,T=T,JF=a['I'],mean=a['mean'],peak=a['peak'],JM=np.trapezoid(M,t),maxM=a['moment'],
                torque=a['torque'],rate=a['rate'][0],age=a['age'],score=a['quality'],case=a['case'],raw0=d[0,0],
                outbound=a['phase'][0],hold=a['phase'][1],ret=a['phase'][2],errorhip=a['track'][0],errorknee=a['track'][1],
                jerkhip=a['motion']['j']['rms'][0],jerkknee=a['motion']['j']['rms'][1],
                human_h_max=a['motion']['j']['peak'][0],human_k_max=a['motion']['j']['peak'][1]))
        for mode in ('raw',5,21):
            x=d[:,9:11] if mode=='raw' else savgol_filter(d[:,9:11],mode,3,axis=0)
            acc=np.gradient(x,t,axis=0,edge_order=2);jerk=np.gradient(acc,t,axis=0,edge_order=2)
            for axis in (0,1):
                for k,X in [('velocity',x),('acceleration',acc),('jerk',jerk)]:
                    motion.append(dict(tag=tag,method=mode,axis=axis,metric=k,**ec.stats(np.degrees(X[:,axis]))))
        first=0
        for i,name in enumerate(('OUTBOUND','HOLD','RETURN')):
            j=len(t)-1 if i==2 else first+int(round(a['phase'][i]/.00025))
            assert first<j<len(t)
            z=slice(first,j+1)
            stages.append(dict(tag=tag,phase=name,T=t[j]-t[first],JF=np.trapezoid(norm(d[z,1:4]),t[z]),JM=np.trapezoid(M[z],t[z])))
            first=j
        assert abs(sum(z['JF'] for z in stages if z['tag']==tag)-a['I'])<1e-7
        if tag in ('B_S','B_E'):continue
        for other in dict.fromkeys(['B_S','B_E']+(['D0','D5'] if tag not in ('P5_C3','D0','D5') else [])):
            y=ec.compare(r,outputs[other])
            dump(tag+'_vs_'+other+'.json',y)
            z=next(x for x in summary if x['tag']==other);sf=summary[-1]
            dtime=(z['T']-T)*(sf['mean']+z['mean'])/2
            dmean=(z['mean']-a['mean'])*(z['T']+T)/2
            assert abs(dtime+dmean-(z['JF']-sf['JF']))<1e-7
            diff.append(dict(candidate=tag,ref=other,pass_original=y['acceptance_pass'],
                     fails='|'.join(y['failed_requirements']),dense_saved=z['JF']-sf['JF'],dense_pct=100*(1-sf['JF']/z['JF']),
                     time_effect=dtime,mean_effect=dmean,score_gain=y['gain_N_s'],boundary=y['phase_boundary_max_delta_deg']))
    tab('summary.csv',summary);tab('motion.csv',motion);tab('stages.csv',stages);tab('comparison.csv',diff)
    tab('hashes.csv',[dict(path=str(x),sha256=ec.sha(x)) for x in inputs])
if __name__=='__main__':main()
