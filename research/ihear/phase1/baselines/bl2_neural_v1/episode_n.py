"""A fresh RT2 simulation in a new process. No state restoration, servo replay or model teacher."""
from study import *
import ast, inspect, gzip, traceback, resource, tempfile, fcntl
sys.path.insert(0,str(T))
import episode as bl
from common import rt,dump
import seal
import metrics15 as gates
from traction_mpc_stage4.measurement import MeasurementNoise

def setup(j):
    h,seed=j['h'],j['noise']
    if j['split']=='test':
        freeze=read(P/'protocol/frozen.json')
        assert h in freeze['subjects'] and seed in TESTSEEDS and j in freeze['jobs'].values()
        for file,digest in freeze['files'].items():assert sha(file)==digest,file
        vec=freeze['subjects'][h]
    else:
        assert j['split'] in ['qual','train','baseline','dev','recheck']
        assert h in (DEV if j['split']=='dev' else TRAIN) and seed in NOISE
        vec=None
        if h.startswith('N'):vec=read(A/'protocol/new.json')[h]
        if h.startswith('U'):vec=read(T/'protocol/new.json')[h]
    # Explicit allowlist. BL1 sealed cases are never read by this adapter.
    cfg=bl.s.c.settings(1 if h=='D1' else 0,'dev',0)
    if h=='D2':vec=read(L/'runs/D2early/start.json')['case']['physical']
    case=cfg['qualification_case']
    if vec:
        if isinstance(vec,dict):case['physical']=vec
        else:
            height,mass,k,d,t,s,f,x,z=vec
            case['physical'].update(height_m=height,body_mass_kg=mass,
                passive_stiffness_nm_rad=[k,k],passive_damping_nms_rad=[d,d],
                thigh_length_scale=t,shank_length_scale=s,cuff_fraction_of_shank=f,hip_translation_xz_m=[x,z])
        case.update(case_key='bl2n_'+h,evidence_category='bl2n_simulation')
    if seed:
        native=rt.MeasurementCase
        # Keep physical cuff sensing uncorrupted for the frozen left-endpoint integrals.
        rt.MeasurementCase=lambda **kw:native(**kw,seed=seed,noise=MeasurementNoise(
            robot_position_std_rad=0.00005,robot_velocity_std_rad_s=0.0003))
    ctrl=read(T/'protocol/validation.json')[(j['arm'] if j['arm'] in ARMS else 'B')+'U0']['controller']
    return cfg,bl.Live(dict(controller=ctrl))

class Storage:
    """Change only the last output expression of the hash-checked serializer, after simulation."""
    def __init__(self):
        fn=rt.persist_runtime_artifacts
        tree=ast.parse(inspect.getsource(fn))
        node=tree.body[0]
        assert ast.unparse(node.body[-1]).startswith("(output_dir / 'runtime_artifacts.json').write_text(")
        node.body[-1]=ast.parse('sink(payload)').body[0]
        ns={**vars(rt),'sink':self.accept}
        exec(compile(tree,'<bl2n-memory-output>','exec'),ns)
        rt.persist_runtime_artifacts=ns[fn.__name__]
        self.payload=None
    def accept(self,payload):
        self.payload=payload
    def audit(self,tmp,out,ev):
        a=seal.a
        a.S=a.r.S=tmp/'scores'
        seal.d.S=a.S
        seal.d.R=a.R=tmp/'runs'
        native=a.read
        raw=rt._jsonable(self.payload) if self.payload else {}
        a.read=lambda p:raw if p.name=='runtime_artifacts.json' else native(p)
        a.score_run(out)
        score=read(a.S/(out.name+'.audit.json'))
        dwell=raw.get('sample_supported_dwell') or []
        acc=0.;hits=[]
        for i,x in enumerate(dwell,1):
            assert x['valid']==(x['original_at_goal'] and x['dwell_projection']['ready'])
            acc=acc+x['credited_s'] if x['two_valid_contiguous_samples'] else 0.
            if acc+1e-12>=.5:hits.append(i)
        if score['verified']:assert hits and hits[-1]==len(dwell)==score['phases']['HOLD']['n']
        score['dwell']=dict(samples=len(dwell),first=hits[0] if hits else None,continuous=acc)
        score['protection']=raw.get('safe_fallback_events',[])
        score['execution_failure']=raw.get('execution_failure')
        return score,raw

def archive(out,store):
    if not store:return
    f=out/'native/runtime_artifacts.json.gz'
    f.parent.mkdir(exist_ok=True)
    # Uncompressed JSON never goes to disk. Re-read the compressed stream to verify its digest.
    h=hashlib.sha256()
    with gzip.open(f,'xb',compresslevel=1) as dest:
        for i,(key,value) in enumerate(store.items()):
            buf=(('{' if i==0 else ',')+js(key)+':'+js(value)).encode()
            h.update(buf);dest.write(buf)
        dest.write(b'}');h.update(b'}')
    ck=hashlib.sha256()
    with gzip.open(f,'rb') as src:
        while data:=src.read(1<<20):ck.update(data)
    assert ck.digest()==h.digest()
    create(out/'lossless.json',dict(sha256=h.hexdigest(),stored=f.stat().st_size))

def execute(queue,n):
    import mujoco, scipy
    start=time.time()
    j=read(queue)[n]
    dest=R/n
    dest.mkdir()
    cfg,hook=setup(j)
    bl.instrument()
    store=Storage()
    create(dest/'start.json',dict(job=j,epoch=start,cmd=sys.argv,seed=0,case=cfg['qualification_case'],
        queue_hash=sha(queue),source=stamp(),python=sys.version,numpy=np.__version__,mujoco=mujoco.__version__,
        scipy=scipy.__version__,runtime=sha(rt.__file__),affinity=list(os.sched_getaffinity(0)),pid=os.getpid()))
    adapter=None
    if j['arm'] not in ARMS:
        from fusion import Feedback
        adapter=Feedback(j)
        adapter.install()
    with tempfile.TemporaryDirectory(prefix='bl2n_') as folder:
        tmp=Path(folder)
        out=tmp/'runs'/n
        out.mkdir(parents=True)
        (tmp/'scores').mkdir()
        hook.install(out,cfg['runtime_capture'])
        ts=time.monotonic()
        try:
            obj=rt.run_executed_case(out/'native',**cfg)
            result=dict(status=obj['status'],abort=obj.get('abort_reason'),task=obj.get('task'))
        except BaseException:
            result=dict(status='EXCEPTION',error=traceback.format_exc())
            print(result)
        result.update(wall=time.monotonic()-ts)
        dump(out/'result.json',result)
        print('physical',n,result['status'],result['wall'])
        # Limit simultaneous expansion of the all-outcome JSON object, never delay a physical tick.
        lock=(P/'logs'/('seal'+str(int(os.environ['CPU'])//2%2)+'.lock')).open('a')
        fcntl.flock(lock,fcntl.LOCK_EX)
        raw=None
        try:
            hook.finish(result)
            if adapter is not None:adapter.save(dest)
            s,raw=store.audit(tmp,out,hook.events)
            p0=s['verified']
            dense=j['split'] in ('qual','test','recheck') or j.get('dense',False) or not p0
            if dense:
                archive(out,raw)
                shutil.copytree(out,dest,dirs_exist_ok=True)
                for path in (tmp/'scores').iterdir():shutil.copy2(path,S/path.name)
            else:
                for k in ('result.json','events.json'):
                    with gzip.open(dest/(k+'.gz'),'xb',compresslevel=1) as fp:fp.write((out/k).read_bytes())
                with gzip.open(dest/'audit.json.gz','xb',compresslevel=1) as fp:fp.write(js(s).encode())
            m={k:s[k] for k in ('status','verified','hashes','phases','timing','counts','reason','dwell','execution_failure','protection') if k in s}
            if j['split']=='train' or j['arm']=='F':
                from objective import reduce_rollout
                m.update(reduce_rollout(j,dest,out,raw,s))
            m.update(wall=time.time()-start,dense=dense,peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
            if result['status']=='EXCEPTION':raise RuntimeError('preserved runtime exception')
            p=dest/'metrics.pending'
            create(p,m)
            p.rename(dest/'metrics.json')
            print('sealed',n,m['status'],m['verified'],m['wall'],m['peak_rss_mb'])
        except BaseException:
            (dest/'error.txt').write_text(traceback.format_exc())
            if store.payload and not (out/'native/runtime_artifacts.json.gz').exists():
                archive(out,raw or rt._jsonable(store.payload))
            shutil.copytree(out,dest,dirs_exist_ok=True)
            for path in (tmp/'scores').iterdir():shutil.copy2(path,S/path.name)
            raise

if __name__=='__main__':execute(Path(sys.argv[1]),sys.argv[2])
