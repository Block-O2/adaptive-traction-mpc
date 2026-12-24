"""One-entry cache of exact construction, independent of any admission or physical state cache."""
from phase_coordinates import Rejected
from exact_completion import completion
import numpy as np
class SharedCompletion:
    def __init__(self):
        self.key=None
        self.value=None
        self.failure=None
        self.hits=0
    def __call__(self,piece,end,phase,limits):
        arrays=(end.p,end.v,phase.length,limits.velocity,limits.acceleration)
        key=(piece.coefficients,piece.exact_duration,*(np.asarray(v,dtype=np.float64).tobytes() for v in arrays))
        if key!=self.key:
            try:
                result=completion(piece,end,phase,limits)
            except Rejected as e:
                self.key,self.value,self.failure=key,None,(e.category,e.detail)
            else:
                self.key,self.value,self.failure=key,result,None
        else:self.hits+=1
        if self.failure:raise Rejected(*self.failure)
        return self.value

