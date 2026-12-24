"""One call per robot FK + human-side wrench sample. Cold Kelvin-Voigt inversion."""
from pathlib import Path
import json
import numpy as np
import mujoco as mj
from mechanics import DT

PAR=json.loads(Path(__file__).with_name('nominal_interface.json').read_text())

def cross(a,b):
    x,y,z=a
    i,j,k=b
    return np.array([y*k-z*j,z*i-x*k,x*j-y*i])

class Observer:
    def __init__(self, stiffness=1.):
        p=PAR
        self.k=stiffness*np.array(p['translation_stiffness_n_m'])
        self.c=np.array(p['translation_damping_ns_m'])/DT
        self.kr=stiffness*p['rotation_stiffness_nm_rad']
        self.cr=p['rotation_damping_nms_rad']/DT
        self.x=self.th=np.zeros(3)
        self.R=np.empty(9)
        self.quat=np.empty(4)
        self.live=False
        assert not any(p['rest_translation_human_m']+p['rest_rotation_rotvec_human_rad'])

    def rotation(self,rr,th):
        a=np.linalg.norm(th)
        mj.mju_axisAngle2Quat(self.quat,th/max(a,1e-18),a)
        mj.mju_quat2Mat(self.R,self.quat)
        return rr@self.R.reshape(3,3).T

    def push(self,r,f):
        if (r.shape!=(18,) or f.shape!=(6,) or not np.isfinite(r).all() or not np.isfinite(f).all()
          or np.linalg.norm(f[:3])>=200 or np.linalg.norm(f[3:])>=60):
            raise ValueError("invalid measurement or wrench outside research domain")
        xp,tp=self.x,self.th
        th=tp
        rr=r[3:12].reshape(3,3)
        for _ in range(PAR['observer_fixed_point_iterations']):
            rh=self.rotation(rr,th)
            force=rh.T@f[:3]
            x=(force+self.c*xp)/(self.k+self.c) if self.live else force/self.k
            couple=rh.T@(f[3:]-cross(rh@x,f[:3]))
            th=(couple+self.cr*tp)/(self.kr+self.cr) if self.live else couple/self.kr
        rh=self.rotation(rr,th)
        lever=rh@x
        omega=r[12:15]-rh@((th-tp)/DT) if self.live else r[12:15]
        vel=r[15:]-cross(omega,lever)-(rh@((x-xp)/DT) if self.live else 0.)
        self.x,self.th,self.live=x,th,True
        o=np.empty(13)
        o[:2]=(r[:3]-lever)[::2]
        o[2:4]=rh[::2,0]
        o[4:7]=vel[0],vel[2],omega[1]
        o[7:]=f
        return o
