"""Memoize pure rational functions. Neither beliefs nor physical admissions are cached."""
from functools import lru_cache
from fractions import Fraction as F
from math import comb
import exact_runtime_reference as exact
import interval_certificate as interval
@lru_cache(maxsize=16384)
def _bounds(c,lo,hi):
    # The original composition trims trailing zeros, even for the identity transform.
    if lo==0 and hi==1:
        c=[F(x) for x in c]
        while len(c)>1 and c[-1]==0:c.pop()
        n=len(c)-1
        b=[sum(c[k]*w for k,w in enumerate(row)) for row in _weights(n)]
        return min(b),max(b)
    return _original(c,lo,hi)
@lru_cache(maxsize=64)
def _weights(n):
    return tuple(tuple(F(comb(i,k),comb(n,k)) for k in range(i+1)) for i in range(n+1))
_original=interval.bounds
def bounds(c,lo,hi):return _bounds(tuple(c),lo,hi)
@lru_cache(maxsize=32768)
def _derivative(c,d):return tuple(_orig_derivative(c,d))
_orig_derivative=exact.derivative
def derivative(c,d):return list(_derivative(tuple(c),d))
def install():
    interval.bounds=bounds
    exact.bounds=bounds
    exact.derivative=derivative

