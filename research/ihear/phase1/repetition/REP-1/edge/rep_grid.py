"""Integer native ownership, plus a separate bit-exact MuJoCo time witness."""
import numpy as np

START = 40960
FIRST = 2048
PER_REP = 6000

def capacity(n,wait):
    if not (1<=n<=30 and wait in (0,40)):
        raise ValueError('REP_CONFIGURATION')
    return n*PER_REP+(n-1)*(10+wait)

def timestamps(ticks):
    # Same binary64 operations, in the same order, as the native integrator.
    # This is only an equality witness. Never write it into a sensor or plant.
    a=np.full(START+20*ticks,.00025)
    np.cumsum(a,out=a)
    return a[START-1::20].copy()

def validate_index(k,rep,start,terminal,total,wait,phase,version,parent,step):
    if not (0<=k<capacity(total,wait) and 1<=rep<=total and
            (start==0 if rep==1 else 0<start<=(rep-1)*(PER_REP+10+wait)) and
            start<=k and 0<=phase<=2 and version==3*(rep-1)+phase and
            parent==FIRST+k and step==START+20*k):
        raise ValueError('REP_GRID')
    if terminal==-1:
        if k-start>=PER_REP:raise ValueError('TASK_LIMIT')
    elif not (rep<total and phase==2 and start<terminal<start+PER_REP and terminal<=k<terminal+10+wait):
        raise ValueError('TRANSITION_LIMIT')

def verify_tick(w_step,k,expected,actual,prev_k):
    if w_step!=START+20*k or k!=prev_k+1 or k<0 or k>=len(expected) or actual!=expected[k]:
        raise ValueError('SAMPLE_GRID')

def local_time(k,start,t,origin,witness):
    if not (0<=start<=k<len(witness) and origin==witness[start] and t==witness[k]):
        raise ValueError('LOCAL_CLOCK')
    return t-origin
