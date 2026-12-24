"""Carry the existing cubic's endpoint through a normal reference fork."""
from dataclasses import dataclass
from fractions import Fraction as F
from functools import cached_property
from types import SimpleNamespace
import math
import numpy as np

from light_packet import LocalSchedule, ONE, jerk_piece
from exact_runtime_reference import ExactPlan
from period44 import H


@dataclass(frozen=True)
class ForkSample:
    q_rad: np.ndarray
    dq_rad_s: np.ndarray
    ddq_rad_s2: np.ndarray
    polynomial_end: tuple


def fork_values(x):
    values=(x.q_rad,x.dq_rad_s,x.ddq_rad_s2)
    exact=getattr(x,'polynomial_end',None)
    if exact is None:
        return tuple(tuple(map(F,row)) for row in values)
    for row,original in zip(values,exact):
        for sample,value in zip(row,original):
            # Nearest-even conversion of the same physical jet. Keep the
            # polynomial value as origin; never spend this budget on motion.
            if float(value)!=sample or abs(F(sample)-value)>F(math.ulp(float(sample)))/2:
                raise ValueError('REFERENCE_FORK_ROUNDING_MISMATCH')
    return exact


class NormalSchedule(LocalSchedule):
    @cached_property
    def polynomial_end(self):
        piece=self.plan.pieces[-1]
        h=piece.exact_duration
        return tuple(tuple(sum(c[k]*factor(k) for k in range(d,len(c)))/h**d
                           for c in piece.coefficients)
                     for d,factor in enumerate((lambda k:1,lambda k:k,lambda k:k*(k-1))))

    def sample(self,t):
        base=super().sample(t)
        if t>=self.duration_s:
            return ForkSample(base.q_rad,base.dq_rad_s,base.ddq_rad_s2,self.polynomial_end)
        return base


def normal_schedule(origin,command,candidate):
    ref=SimpleNamespace(q_rad=origin[0],dq_rad_s=origin[1],ddq_rad_s2=origin[2])
    p=jerk_piece(ref,command)
    return NormalSchedule(ExactPlan((p,)),ONE,candidate,version='pilot4_local_v1',
                          endpoint_native_steps=round(H/.00025))
