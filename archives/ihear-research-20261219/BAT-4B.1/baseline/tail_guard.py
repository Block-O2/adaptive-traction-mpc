"""Last two parent releases with one earlier wake. All release lower bounds
stay intact. This is a measurement parameter, never a new deadline or lease.
"""
from bridge_packet import *
@contextmanager
def parent_wake():
    early=int(next((x[5:] for x in sys.argv[6:] if x.startswith('tail=')),'2'))
    assert early in (1,2,3,4)
    gen=span.generate
    def build():
        s=gen()
        # Paid by the existing physics owner. Never touches the pending slot.
        s=once(s,'        wait_release(t[0]);','''        if (t[0] && a->count==19 && i>19-TAIL) {
            while(nanosec()<t[0]) {
                __builtin_ia32_pause();
                std::atomic_signal_fence(std::memory_order_seq_cst);
            }
        } else wait_release(t[0]);'''.replace('TAIL',str(early)))
        store('last_wake.json',dict(tail=early,release='each native lower bound retained'))
        return s
    with patch.object(span,'generate',build):yield
def trial():
    with parent_wake(),packet_scope():
        slack_run(SameTask,PacketFront,share_robot)
if __name__=='__main__':trial()
