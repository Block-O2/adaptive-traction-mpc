"""Dyadic subdivisions of rational Bernstein polygons, with exact outward conversion."""
from fractions import Fraction
from functools import lru_cache
from math import comb
import numpy as np

@lru_cache(8192)
def polygon(c,depth,index):
    if depth==0:
        c=tuple(Fraction(x) for x in c)
        while len(c)>1 and c[-1]==0:c=c[:-1]
        n=len(c)-1
        return tuple(sum(c[k]*Fraction(comb(i,k),comb(n,k)) for k in range(i+1)) for i in range(n+1))
    return halves(c,depth-1,index//2)[index%2]

@lru_cache(8192)
def halves(c,depth,index):
    row=polygon(c,depth,index)
    left=[row[0]]
    right=[row[-1]]
    while len(row)>1:
        row=tuple((a+b)/2 for a,b in zip(row,row[1:]))
        left.append(row[0])
        right.append(row[-1])
    return tuple(left),tuple(reversed(right))

def install():
    import light_packet as p
    original=p.qbox
    def qbox(piece,left=Fraction(0),right=Fraction(1)):
        if left==0 and right==1:return original(piece)
        width=right-left
        if width==0:
            denominator=left.denominator
            if denominator&(denominator-1):return original(piece,left,right)
            depth=denominator.bit_length()-1
            n=min(left.numerator,denominator-1)
            edge=-1 if left==1 else 0
            bounds=[(v[edge],v[edge]) for v in (polygon(c,depth,n) for c in piece.coefficients)]
        else:
            denominator=width.denominator
            if width.numerator!=1 or denominator&(denominator-1) or (left*denominator).denominator!=1:
                return original(piece,left,right)
            bounds=[(min(v),max(v)) for v in (polygon(c,denominator.bit_length()-1,int(left*denominator)) for c in piece.coefficients)]
        return np.asarray([(np.nextafter(float(a),-np.inf),np.nextafter(float(b),np.inf)) for a,b in bounds])
    p.qbox=qbox
