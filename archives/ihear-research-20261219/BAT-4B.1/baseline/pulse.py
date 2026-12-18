"""Bounded catch-up on real, already-authorized native steps.
Sleep only to the end of a short sub-group, never earlier than its release.
Never merge the last old step, a sensor, an authorization or native checks.
"""
from cold_assets import *
def item(name,default):
    return next((z[len(name)+1:] for z in sys.argv[6:] if z.startswith(name+'=')),default)
def extra_cores():
    v=item('spare',None)
    if v is None:return ()
    a=tuple(map(int,v.split(',')))
    b=tuple(map(int,os.environ['CPU_PAIR'].split(',')))+(int(os.environ['PHYS_CPU']),)
    require(len(a)==3 and len(set(a+b))==6 and 2 not in a and all(0<=n<os.cpu_count() for n in a),'AFFINITY')
    return a
@contextmanager
def coalesce():
    size=int(item('batch','1'));spare=extra_cores();tail=int(item('tail','1'))
    require(tail in (1,2),'WAKE_BOUNDS')
    require(size in (1,2,3,6),'BOUNDED_LAG')
    base=span.generate
    def generate():
        src=base()
        src=once(src,'        wait_release(t[0]);','''        Int due=t[0];
        if(a->count==19 && due && i<18){
            int end=i+(BLOCK-1-i%BLOCK);
            due=a->release+250000*end;
            if(end>17 || due<t[0]) { a->result=-61;return; }
        }
        if(due && a->count==19 && i>19-TAIL) {
            while(nanosec()<due) {
                __builtin_ia32_pause();
                std::atomic_signal_fence(std::memory_order_seq_cst);
            }
        } else wait_release(due);'''.replace('BLOCK',str(size)).replace('TAIL',str(tail)))
        if spare:
            src=once(src,'CPU_SET(core,&set);','CPU_SET(core,&set);CPU_SET('+str(spare[2])+',&set);')
            src=once(src,'pthread_setaffinity_np(pthread_self(),sizeof(set),&set);','''int rc=pthread_setaffinity_np(pthread_self(),sizeof(set),&set);
            cpu_set_t live;CPU_ZERO(&live);
            if(rc || pthread_getaffinity_np(pthread_self(),sizeof(live),&live) || !CPU_EQUAL(&set,&live))
                bad_mask.store(true);''')
            src=once(src,'    Port* port=nullptr;','    std::atomic<bool> bad_mask{false};\n    Port* port=nullptr;')
            src=once(src,'if(l->job||l->quit)return 0;','if(l->job||l->quit||l->bad_mask.load())return 0;')
            src=once(src,'g.unlock();execute_span(p);g.lock();',
                'g.unlock();if(!bad_mask.load())execute_span(p);else p->result=-62;g.lock();')
        store('wake_policy.json',dict(width=size,closing_steps=tail,spare=spare,added_wait_bound_us=(size-1)*250))
        return src
    with patch.object(span,'generate',generate):yield
class Allocation:
    def boot(self,w,d):
        extra=extra_cores()
        if extra:
            # Only this process and the child forked by this controller.
            child=self.proc.link.pid
            require(child>0 and 'PPid:\t'+str(os.getpid())+'\n' in Path('/proc/'+str(child)+'/status').read_text(),'NOT_MY_CHILD')
            original=[int(k) for k in os.environ['CPU_PAIR'].split(',')]
            self.mask_info=[]
            for i,pid in enumerate((0,child)):
                old=os.sched_getaffinity(pid)
                require(old=={original[i]},('WRONG_INITIAL_MASK',pid,old))
                new=old|{extra[i]}
                os.sched_setaffinity(pid,new)
                require(os.sched_getaffinity(pid)==new,'WRONG_AFFINITY')
                self.mask_info.append([pid,sorted(new)])
            store('local_pins.json',self.mask_info)
        super().boot(w,d)
class PulseFront(Allocation,AssetFront):pass
def measure():
    with coalesce(),packet_scope():slack_run(SameTask,PulseFront,share_robot)
if __name__=='__main__':measure()
