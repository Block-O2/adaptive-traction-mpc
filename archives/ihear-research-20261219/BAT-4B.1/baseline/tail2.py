"""C1b at a fixed window, one additional PREDECESSOR interval still due.
No step released early. The final interlock and sequence of controls are unchanged.
"""
from one_sample import *
class TFront(SingleFront):reserve_steps=2
class TLoad(SingleLoad):reserve_steps=2
class Two(Whole):reserve_steps=2
if __name__=='__main__':
    if 'exposure' in sys.argv:
        with private_servo(float(sys.argv[7])):whole(Two,TLoad,prepare_edge)
    else:whole(Two,TFront)
