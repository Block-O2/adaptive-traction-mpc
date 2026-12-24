"""Projection in the tangent direction of the original active sleeve constraint.
The independent NumPy route also serves as the reference for C++ launch logs.
"""
import numpy as np

def share(k,dt,horizon):
    t=k*dt/horizon
    if t<=3:return 1.
    if t>=5:return 0.
    u=(t-3.)*.5
    return 1.-u**3*(10.+u*(-15.+6.*u))

def distribute(k,horizon,mass,grad,bound,request,adjusted):
    blend=share(k,.005,horizon)
    if not blend:return adjusted
    tangent=np.array([-grad[1],grad[0]])
    metric=mass+.03*np.eye(2)
    curvature=tangent@metric@tangent
    if curvature<=1.e-15:return adjusted
    shift=-(tangent@metric@(adjusted-request))/curvature
    for j,t in enumerate(tangent):
        if abs(t)>1e-15:
            ends=(np.array([-bound[j],bound[j]])-adjusted[j])/t
            shift=max(min(ends),min(max(ends),shift))
    result=adjusted+blend*shift*tangent
    if abs(grad@(result-adjusted))>1e-10 or np.any(abs(result)>bound+1e-10):
        raise ValueError('SUPPORT_TANGENT')
    return result
