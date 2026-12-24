"""Evaluate the certified polynomial on the 0.25 ms native lattice.

The local schedule uses identity joint coordinates. A piece of N native steps
has normalized coordinate k/N. Keep an integer numerator for each derivative
and round just once on conversion to the float consumed by the B contract.
"""
from fractions import Fraction
from math import lcm
from types import SimpleNamespace
import numpy as np

DT=.00025
class Grid:
    def __init__(self,s):
        self.parts=[]
        self.polynomial_end=getattr(s,'polynomial_end',None)
        end=0
        if not (np.array_equal(s.coordinates.start,[0,0]) and np.array_equal(s.coordinates.sign,[1,1])):
            raise ValueError('unexpected local coordinate system')
        for p in s.plan.pieces:
            count=round(p.duration/DT)
            if abs(count*DT-p.duration)>1e-12:
                raise ValueError('off-grid piece')
            rows=[]
            for cs in p.coefficients:
                co=list(map(Fraction,cs))
                for order in range(3):
                    value=[v/(p.exact_duration**order * count**i) for i,v in enumerate(co)]
                    den=lcm(*(v.denominator for v in value))
                    rows.append((tuple(int(den*v) for v in reversed(value)),den))
                    co=[i*co[i] for i in range(1,len(co))] or [Fraction(0)]
            self.parts.append((end,end+count,rows))
            end+=count
        self.count=end
    def at(self,i):
        if i<0 or i>self.count:
            raise ValueError('uncovered grid point')
        for start,end,rows in self.parts:
            if i<end or end==self.count:
                break
        k=i-start
        out=[]
        for co,den in rows:
            n=0
            for v in co:
                n=n*k+v
            out.append(n/den)
        data=np.array(out).reshape(2,3).T
        if i==self.count and self.polynomial_end is not None:
            from normal_reference import ForkSample
            return ForkSample(*data,self.polynomial_end)
        return SimpleNamespace(q_rad=data[0],dq_rad_s=data[1],ddq_rad_s2=data[2])

