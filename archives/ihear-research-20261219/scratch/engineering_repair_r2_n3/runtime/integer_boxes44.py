"""Exact dyadic Bernstein enclosures using a shared integer denominator per axis."""
from fractions import Fraction
from functools import lru_cache
from math import comb,lcm,inf,nextafter
import numpy as np


@lru_cache(16384)
def polygon(coeff):
    values=list(map(Fraction,coeff))
    while len(values)>1 and values[-1]==0:values.pop()
    n=len(values)-1
    den=lcm(*(v.denominator*comb(n,k) for k,v in enumerate(values)))
    base=[v.numerator*(den//(v.denominator*comb(n,k))) for k,v in enumerate(values)]
    return tuple(sum(comb(i,k)*base[k] for k in range(i+1)) for i in range(n+1)),den


@lru_cache(32768)
def subcell(coeff,depth,index):
    if not depth:return polygon(coeff)
    row,den=subcell(coeff,depth-1,index//2)
    n=len(row)-1
    left=[]
    right=[]
    for remaining in range(n,-1,-1):
        left.append(row[0]<<remaining)
        right.append(row[-1]<<remaining)
        row=tuple(a+b for a,b in zip(row,row[1:]))
    return (tuple(reversed(right)) if index%2 else tuple(left)),den<<n


def install():
    import light_packet as lp
    previous=lp.qbox
    def enclosure(piece,left=Fraction(0),right=Fraction(1)):
        width=right-left
        if width==0:
            den=left.denominator
            depth=den.bit_length()-1
            index=min(left.numerator,den-1)
        else:
            den=width.denominator
            depth=den.bit_length()-1
            index=int(left*den)
            if width.numerator!=1 or left*den!=index:return previous(piece,left,right)
        if den!=1<<depth:return previous(piece,left,right)
        out=[]
        for axis in piece.coefficients:
            vals,scale=subcell(axis,depth,index)
            if not width:vals=(vals[-1] if left==1 else vals[0],)
            out.append((nextafter(min(vals)/scale,-inf),nextafter(max(vals)/scale,inf)))
        return np.array(out)
    lp.qbox=enclosure
