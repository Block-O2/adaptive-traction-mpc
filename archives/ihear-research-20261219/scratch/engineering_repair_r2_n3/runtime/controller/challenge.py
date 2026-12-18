"""Single Scientific development stressor. Declare one failed local solve before arbitration."""
from baseline import *
import runpy,sys,json
import light_policy
original=light_policy.feasible_range
calls=0
def unavailable(*args,**kw):
    global calls
    lo,hi=original(*args,**kw);calls+=1
    if calls==21:return hi+1.,lo-1.
    return lo,hi
if __name__=='__main__':
    light_policy.feasible_range=unavailable
    sys.argv=[str(P/'run_light.py'),'recovery','C3','--epoch-profile','cached']
    runpy.run_path(str(P/'run_light.py'),run_name='__main__')
    (P/'runs/recovery/challenge.json').write_text(json.dumps(dict(override='one unavailable MPC solve',ordinal=21,total_calls=calls,qualification_case=False)))
