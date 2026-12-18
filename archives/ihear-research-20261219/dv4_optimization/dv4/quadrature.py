"""GL node evaluation for an ExactPiece. All intermediate operations are integer."""
from fractions import Fraction
import numpy as np
from fast import _integer_poly,deriv
def exact_jets(piece,times):
    h=piece.exact_duration;hn,hd=h.numerator,h.denominator
    # ExactPiece also permits binary64 coefficients. Lift them before differentiation.
    axes=[tuple(x if isinstance(x,Fraction) else Fraction(x) for x in axis) for axis in piece.coefficients]
    polys=[[_integer_poly(deriv(axis,d)) for axis in axes] for d in range(3)]
    values=np.empty((3,len(times),2))
    for i,t in enumerate(times):
        if t==piece.duration:n,k=1,1
        else:
            tn,td=float(t).as_integer_ratio()
            n,k=tn*hd,td*hn
        for d,rows in enumerate(polys):
            for j,(co,den) in enumerate(rows):
                v=co[-1];power=1
                for c in reversed(co[:-1]):
                    power*=k;v=v*n+c*power
                values[d,i,j]=(v*hd**d)/(den*power*hn**d)
    return values
