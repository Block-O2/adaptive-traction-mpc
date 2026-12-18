"""Integrate the single-use rejection hooks with the latest scientific Owner.
Only a closed simulator, with no retry. An enforce failure NEVER falls back
to a scientific STOP or a fabricated command. Trigger arguments are deliberate
faults and not part of the nominal online controller.
"""
from receipted import *
from exit_path import Abort,Displaced,rescue,private_servo

class Attempt(Certified,Abort):pass
class Recover(Binding,Allocation,ConstantsOnly,Packet,InitSame,Mappings,Displaced):pass

def entry(cls=Attempt,pre=Accepted,refused=Recover):
    require(sys.argv[5]=='science' and sys.argv[8] in ('withdraw','absent_reply','exposure'),'SIM_ONLY')
    edge=sys.argv[8]=='exposure'
    with coalesce(),packet_scope(),armed(),symmetric_limit() as hits,wait_at_writer(),intra_span(),private_servo(float(sys.argv[7])):
        def setup(r):
            r.torque_hits=hits
            share_robot(r)
            if edge:prepare_edge(r)
            else:rescue.prepare(r)
        store('binding.json',dict(front=[v.__module__+'.'+v.__name__ for v in (refused if edge else pre).__mro__],
                  task=[v.__module__+'.'+v.__name__ for v in cls.__mro__],new_servo_beta=float(sys.argv[7]),cause=sys.argv[8]))
        whole(cls,refused if edge else pre,setup)
if __name__=='__main__':entry()
