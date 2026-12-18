"""Timing knobs change only source scheduling. First plan validity <=50 ms."""
from quick import *
class Timed(Quick):
    def __init__(self,loc,resources):
        self.lead=resources.lead
        self.first_period=resources.first
        require(1<=self.lead<=9 and 7<=self.first_period<=10,'TIMING')
        super().__init__(loc,resources)
def config(r):
    r.lead=int(sys.argv[3])
    r.first=int(sys.argv[4])
if __name__=='__main__':
    trial(int(sys.argv[1]),int(sys.argv[2]),cls=Timed,setup=config)
