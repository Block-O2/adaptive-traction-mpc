"""Main thread only. Exact support map and a private scratchpad for each native call."""
import ctypes as ct, pickle, sys
from dataclasses import replace
import numpy as np
from common import require, P, guard6, Box, now, cpu, store
from prepared import compatible
from transition import _point
from traction_mpc_stage5.controller_interface import EstimatedInterfaceState
from kernels import write

class Support:
    def __init__(self,transition,point):
        self.transition=transition
        self.key=_point(point)
        self.buf=pickle.dumps(transition.h.prepare(point),5)
        self.hits=0
    def prepare(self,h,c,oracle):
        if not self.key or not self.transition.matches(h) or self.key!=_point(c):return h.prepare(c)
        h._validate_candidate(c)
        value=replace(pickle.loads(self.buf),candidate=c)
        if oracle:require(compatible(value,h.prepare(c)),'SUPPORT_MAP_MISMATCH')
        self.hits+=1
        return value

class Observer:
    def __init__(self,obs,lib,oracle):
        self.obs=obs
        self.original=obs._invert_measurement
        self.oracle=oracle
        self.count=0
        self.fn=lib.invert_c
        self.fn.argtypes=[ct.c_void_p,ct.c_double,ct.c_int,ct.c_void_p]
        self.fn.restype=ct.c_int
        self.b=np.zeros(44)
        self.o=np.zeros(30)
        self.ptr=self.b.ctypes.data,self.o.ctypes.data
    def invert(self,m,timestamp):
        p=self.obs.parameters
        last=self.obs._last
        if last is None:return self.original(m,timestamp)
        b=self.b
        b[:3]=p.translation_stiffness_n_m
        b[3:6]=p.translation_damping_ns_m
        b[6:9]=p.rest_translation_human_m
        b[9:12]=p.rest_rotation_rotvec_human_rad
        b[12]=p.rotation_stiffness_nm_rad
        b[13]=p.rotation_damping_nms_rad
        b[14:17]=last.displacement_human_m
        b[17:20]=last.rotation_error_human_rad
        b[20:23]=m.cuff_force_vector_n
        b[23:26]=m.cuff_moment_vector_nm
        b[26:29]=m.attachment_position_m
        b[29:38]=m.attachment_rotation_matrix.reshape(9)
        b[38:41]=m.attachment_velocity_m_s
        b[41:44]=m.attachment_angular_velocity_rad_s
        if not self.fn(self.ptr[0],timestamp-last.sample_timestamp_s,p.observer_fixed_point_iterations,self.ptr[1]):
            return self.original(m,timestamp)
        o=self.o
        r=EstimatedInterfaceState(sample_timestamp_s=timestamp,displacement_human_m=o[:3].copy(),
            velocity_human_m_s=o[3:6].copy(),rotation_error_human_rad=o[6:9].copy(),
            angular_velocity_human_rad_s=o[9:12].copy(),human_position_world_m=o[12:15].copy(),
            human_rotation_world=o[15:24].reshape(3,3).copy(), human_velocity_world_m_s=o[24:27].copy(),
            human_angular_velocity_world_rad_s=o[27:].copy(),measured_force_world_n=b[20:23].copy(),
            measured_moment_world_nm=b[23:26].copy())
        if self.oracle:
            ref=self.original(m,timestamp)
            if not compatible(ref,r):
                raise ValueError(('OBSERVER_DIFF',timestamp,{k:np.max(abs(v-getattr(r,k))) for k,v in vars(ref).items()}))
        self.count+=1
        return r

class Rapid:
    def __init__(self,lib,oracle):
        self.oracle=oracle
        self.buf=np.zeros(47)
        self.ptr=self.buf.ctypes.data
        self.calc=lib.extrema_c
        self.calc.argtypes=[ct.c_void_p,ct.c_double]
        self.calc.restype=None
        self.check=lib.interior_c
        self.check.argtypes=[ct.c_void_p]
        self.check.restype=ct.c_int
        self.count=0
    def poses(self,q,v,a,dt):
        b=self.buf
        b[:2]=q
        b[2:4]=v
        b[4:6]=a
        self.calc(self.ptr,dt)
        return b[14:16].copy(),b[6:14].reshape(4,2).copy()
    def interior(self,g,measured,predicted,gaps,torque,raw):
        if torque.shape!=(6,) or raw.shape!=(6,) or torque.dtype!=np.float64 or raw.dtype!=np.float64 or torque.tobytes()!=raw.tobytes() or not np.isfinite(torque).all():return False
        b=self.buf
        b[16:20]=g.rom.reshape(4)
        b[20:22]=g.spec.task_joint_velocity_limit_rad_s
        b[22:24]=g.spec.task_joint_acceleration_limit_rad_s2
        b[24:30]=measured
        b[30:36]=predicted
        b[36]=g.config['cuff_force_limit_n']
        b[37]=g.config['cuff_moment_limit_nm']
        b[38:43]=tuple(gaps.values())
        self.count+=1
        return self.check(self.ptr)==1
    def oracle_row(self,g,cmd,row):
        ref=P.ScientificGuard.__new__(P.ScientificGuard)
        ref.__dict__.update(vars(g))
        ref.fast=[]
        ref.writer=lambda c:None
        P.ScientificGuard.write(ref,cmd)
        v=dict(ref.fast[-1])
        v.pop('written')
        require(compatible(v,row),'FAST_ROW_DIFFERENT')
