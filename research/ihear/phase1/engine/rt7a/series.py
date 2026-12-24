"""B2 harness, same sensor, support, affinity and controller. Add registered physical perturbations only."""
from matrix import *
import sys,os
def study():
    for k,v in read('cd_lock.json')['files'].items():assert digest(k)==v,k
    return read('cd_cases.json')
def perturb(root,j):
    if 'change' not in j:return
    # Add delta stiffness and damping as an equivalent time-dependent passive torque
    # at both force evaluations. Leave MuJoCo's nominal implicit damping unchanged.
    p=root/'lane.cpp'
    s=p.read_text()
    key='for(int i=0;i<m->nv;i++)d->qfrc_applied[i]+=force_buf[i];'
    assert s.count(key)==1
    code="""
    {const double z=std::min(1.,std::max(0.,(d->time-1.005-(%s))/(%s)));
     const double gain=z*z*(3.-2.*z), k[]={%s,%s}, b[]={%s,%s};
     for(int i=0;i<2;++i)
        d->qfrc_applied[i]-=gain*(k[i]*(d->qpos[i]-m->qpos_spring[i])+b[i]*d->qvel[i]);}
    """%tuple(j['change'])
    p.write_text(s.replace(key,key+code))
if __name__=='__main__':
    import campaign as c
    c.P=study()
    label=c.label
    ver=Path('versions',label)
    if label=='B2':
        assert read(ver/'manifest.json')==read('../iHEAR-HI3-C3-AB/versions/B2/manifest.json')
    if label.startswith('D') and os.environ.get('CD_MODE')=='write':
        from release import authorize
        authorize()
    # Same launcher with one plant seam before the per-run C++ compile.
    import inspect
    c.perturb=perturb
    src=inspect.getsource(c.execute)
    assert src.count('    pair,physics,shadow=')==1
    exec(src.replace('    pair,physics,shadow=', '    perturb(root,j)\n    pair,physics,shadow='),vars(c))
    proof=dict(lock=digest('cd_lock.json'),script=digest(__file__),mode=os.environ.get('CD_MODE','fixed'),fault=os.environ.get('CD_FAULT',''))
    runfile=ver/'driver.json'
    if not runfile.exists():dump(runfile,proof)
    assert read(runfile)==proof
    names=c.names
    jobs=list(c.P['jobs'])
    if names==['dev']:jobs=[k for k in jobs if 'blind' not in c.P['jobs'][k]['group']]
    elif names==['blind']:jobs=[k for k in jobs if 'blind' in c.P['jobs'][k]['group']]
    elif names!=['rest']:jobs=names
    assert jobs and all(k in c.P['jobs'] for k in jobs)
    jobs=[k for k in jobs if not (c.base/k).exists()]
    with c.ThreadPoolExecutor(c.slots.qsize()) as pool:list(pool.map(c.execute,jobs))
