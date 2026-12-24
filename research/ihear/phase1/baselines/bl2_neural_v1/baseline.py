from study import *
if __name__=='__main__':
    if 'off' in sys.argv:
        batch({'off':job()})
        b=summary('off')
        assert b['verified'] and b['hashes']==read(T/'scores/off.audit.json')['hashes'] and len(b['hashes'])==8
        log(off_equivalence=b['hashes'])
    else:
        jobs={base(h,seed):job(h,seed,split='baseline',dense=seed==0) for seed in NOISE for h in TRAIN}
        batch(jobs,int(sys.argv[1]))
        for n in jobs:log(baseline=n,p0=summary(n)['verified'],jf=summary(n).get('phases',{}).get('TASK',{}).get('jf'))
