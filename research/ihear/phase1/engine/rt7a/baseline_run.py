import os,sys,json,time,traceback,hashlib
from pathlib import Path
from liveid import LiveID,case_for,clock
sys.path.insert(0,os.environ['BL0'])
from common import rt,settings,sha,H
from unittest.mock import patch
def main():
    tag=sys.argv[1]
    dst=H/'runs'/tag
    dst.mkdir(exist_ok=False)
    args=settings(0,'dev',0)
    assert args['qualification_arm']=='commissioning_only'
    args['qualification_case']=case_for(args['qualification_case'])
    log=LiveID(rt,dst)
    base=rt._initialize_loaded_runtime
    start=clock()
    record=dict(tag=tag,start=start,cpu=list(os.sched_getaffinity(0)),pid=os.getpid(),
        wrapper=sha(Path(os.environ['BL0'])/'common.py'),runtime=sha(Path(rt.__file__)),
        mode=os.environ['XH_MODE'],options=args['autonomous_recovery_options'],case=args['qualification_case']['case_key'])
    (dst/'start.json').write_text(json.dumps(record,indent=2))
    try:
        with patch.object(rt,'_initialize_loaded_runtime',lambda *a,**kw:log.initialize(base(*a,**kw))),patch.object(rt,'_fit_and_replay_commissioning',log.fit):
            result=rt.run_executed_case(dst/'native',**args)
        record.update(status=result['status'],abort=result.get('abort_reason'))
    except BaseException:
        record.update(status='EXCEPTION',error=traceback.format_exc())
        raise
    finally:
        record.update(end=clock(),wall=(clock()[0]-start[0])*1.e-9)
        (dst/'result.json').write_text(json.dumps(record,indent=1))
        log.finish()
        print(tag,record['status'],record['wall'],flush=True)
if __name__=='__main__':main()
