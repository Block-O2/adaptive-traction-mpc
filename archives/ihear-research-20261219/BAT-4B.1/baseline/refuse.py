"""Current controller, one deliberate perturbation per clean process."""
from cadence import *
from fault_latest import NewCases
class Reject(NewCases,Accounted):pass
if __name__=='__main__':simulate(Reject)
