"""One native dispatch per 20-step parent. No change to h, E, A, admission or ACK."""
from entry_ready import *
class First(EarlyBound):native_tail=True
class FirstLoad(EarlyBoundLoad):native_tail=True
class Closed(Native):native_tail=True
if __name__=='__main__':
    if 'exposure' in sys.argv:
        def stage(r):prepare_station(r);prepare_edge(r)
        with private_servo(float(sys.argv[7])):whole(Closed,FirstLoad,stage)
    else:whole(Closed,First,prepare_station)
