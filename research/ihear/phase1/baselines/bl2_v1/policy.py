"""Pure bounded-callback interface. All angles and velocities are SI."""
import math
import numpy as np

L=np.radians([115.,110.])
def fall(p,a,b):
    if p<=a:return 1.
    if p>=b:return 0.
    u=(p-a)/(b-a)
    return (1.-u)**2*(1.+2.*u)

def infer(o,theta,phi):
    assert o['phase']=='RETURN'
    q=np.array(o['estimated_q_dq'][:2])
    hip,knee=(np.radians(120.)-q)/L
    p=.5*(hip+knee)
    early=fall(p,.02,.13)
    mid=(1.-early)*fall(p,.37,.53)
    speed=(1.-early)*fall(p,.48,.68)
    h,k,v,w,h2,k2,v2,w2=theta
    lag=np.array([h,k])*early+np.array([h2,k2])*mid
    dv=np.array([v,w])*early+np.array([v2,w2])*speed
    detail=dict(progress=p,basis=[early,mid,speed],open_loop=[*lag,*dv])
    if phi is not None:
        # Deviations around the measured envelope on development B. No case lookup.
        f=(math.hypot(*o['force'])-(44.+60.*p))/10.
        m=(math.hypot(*o['moment'])-(1.+4.*p*p))/.6
        r=(hip-knee)/.04
        age=o['source']-o['measured_at']
        assert age>=-1.e-10
        a,b,c,d=phi
        lag[0]+=a*f*early+c*r*mid
        dv[0]+=b*f*early
        dv[1]+=d*m*speed
        detail.update(features=[f,m,r],age=age)
    # Parameters in percentage points. Scale the natural terminal velocity
    # for the proposed position, exactly as in BL1.5. Zero velocities stay zero.
    ds=-sum(lag)/200.
    dr=(lag[1]-lag[0])/100.
    dq=-L*np.array([ds+dr/2.,ds-dr/2.])
    B=next(x for x in o['candidates'] if x['label']==o['greedy'])
    position=np.asarray(B['delta'])+dq
    alpha=-position/L
    scale=1.+dv/100.
    detail.update(B=B,ds=ds,dr=dr,dq=dq,alpha_raw=alpha,scale=scale)
    if not np.isfinite([ds,dr,*dv,*alpha]).all():raise ValueError('nonfinite output')
    if not np.any(lag) and not np.any(dv):
        return dict(kind='B'),detail
    # Position in the same native interval. Preserve the B delta exactly if
    # only terminal speed is modified. The original admission rejects bad scales.
    act=dict(kind='expanded',scale=scale.tolist(),extra=0)
    if np.any(lag):
        bounded=np.clip(alpha,0.,.2)
        detail['projection']=(bounded!=alpha)
        act['alpha']=bounded.tolist()
    return act,detail
