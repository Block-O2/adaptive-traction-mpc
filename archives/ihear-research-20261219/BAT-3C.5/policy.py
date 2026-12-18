"""Authorization experiments only, with no physical output interface."""
import types
import study
from handoff import *
assert Path(study.__file__).resolve()==Path('../BAT-3C.4/study.py').resolve()
sys.path[:0]=[str(Path.cwd()),str(Path('../BAT-3C.4').resolve())]

def limits(age_ns):
    return 0 <= age_ns < 100_000_000, 0 <= age_ns < 55_000_000

def source_age(p,q,k):
    # Keep BAT's packet-source check on following writes too, not only on activation.
    for r,t in ((p,k),(q,k+1)):
        if not 0 <= r.origin <= r.source <= r.begin <= t or not limits((t-r.source)*H)[0]:
            return 'SOURCE100'
    return 'OK'

def using(fn,**bindings):
    """Private function namespace, no patching upstream globals."""
    alt=types.FunctionType(fn.__code__,dict(fn.__globals__,**bindings),fn.__name__,fn.__defaults__)
    alt.__kwdefaults__=fn.__kwdefaults__
    return alt

class Historical(Gate):
    review4=using(Gate.review4,check_age=source_age)

def v1(lead):
    run=using(study.replay,Gate=Historical,check_age=source_age,Process=lambda tag:Process('V1'+tag))
    run(lead)
