"""Isolated diagnostic: with the A.5 math and measured source unchanged,
can deferring (never anticipating) the robot-low latch cover the old failure?
All gates and the original assessor remain active. No mode is promoted.
"""
from branches_stop import *
import textwrap
from robot_stop import RobotStop
def gated(hold):
    text=inspect.getsource(RobotStop.command)
    cond='np.max(np.abs(v)) <= self.low'
    assert text.count(cond)==1
    class Deferred(RobotStop):
        first=None
        latched=None
        def confirmed(self,now,ok):
            if not ok:
                self.first=None
                return False
            if self.first is None:self.first=now
            if now-self.first>=hold-1.e-10:
                self.latched=now
                return True
            return False
    src=textwrap.dedent(text.replace(cond,'self.confirmed(now,'+cond+')'))
    (out/'command.txt').write_text(src)
    g=dict(RobotStop.command.__globals__)
    exec(src,g)
    Deferred.command=g['command']
    return Deferred
if __name__=='__main__':
    env=script()
    name,f,row,prev,seed=loaded('old','approach350')
    env['seed']=(f,row,prev,seed)
    folder=out
    results=[]
    # 0 checks exact reproduction, +1, +4, +20 samples bracket the
    # entire observed interval from low latch to the first original violation.
    for d in ([int(x) for x in sys.argv[1:]] or [0,1,4,20]):
        env['RobotStop']=gated(d*.005)
        tag='wait_'+str(d)
        env['simulate'](types.SimpleNamespace(tag=tag,window=5.))
        p=folder/tag
        meta=read(p/'trial.json')
        meta.update(latch_wait_ms=d*5,test='isolated_timing_counterfactual',base_source_hash=meta.pop('servo_sha256'),
                    candidate_sha=hashlib.sha256((out/'command.txt').read_bytes()).hexdigest(),promoted=False)
        (p/'trial.json').write_text(json.dumps(meta))
        z=np.load(p/'native.npz')
        if not d:
            ref=np.load(f/'native.npz');n=int(np.argmin(abs(ref['time']-meta['trigger'])))
            for k in ('human_q','human_v','robot_q','robot_v','torque'):
                np.testing.assert_array_equal(z[k],ref[k][n:n+len(z[k])])
        r=assess(p)
        latched=[x for x in meta['writes'] if x['mode']=='EXTERNAL_HOLD']
        results.append(dict(samples_wait=d,steps=r['steps'],verified_ms=r['steps']*.25,
               first_hold_ms=round((latched[0]['start']-meta['trigger'])*1000,6) if latched else None,
               peak_F=r['peak_force_N'],peak_M=r['peak_moment_Nm'],gap_mm=r['calibrated_m']['distal_shank_m']['minimum']*1000,
               failure=meta['failure'],findings='|'.join(r['findings'])))
        with open(out/'latch.csv','w') as h:
            w=csv.DictWriter(h,fieldnames=results[0]);w.writeheader();w.writerows(results)
