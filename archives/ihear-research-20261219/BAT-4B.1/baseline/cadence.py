"""One switch for the instrumented scientific, strict and diagnostic clocks.
No device driver. The same sensor, safety, history and actual plant are active.
"""
from bound_receipt import *
from rigid import Proof,measure_geometry
class CadenceFront(Proof,Confirmed):pass
class Cadence(Accounted):pass
def simulate(main=Cadence,front=CadenceFront,setup=measure_geometry):
    require(sys.argv[1]=='20' and sys.argv[5] in ('science','diagnostic','enforce'),'ARGUMENTS')
    recorded(main,front,setup)
if __name__=='__main__':simulate()
