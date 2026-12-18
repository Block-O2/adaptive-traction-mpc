// Private simulator actuator interface, exactly one reversible image.
// Included by native_span.cpp after Span. No activation or integration here.
// Four arrays follow data/writer.txt and the original C1b snapshot fields.
struct Port {
    double* live[4];
    double input[18], output[18], ctrl[6];
    Int deadline, ready, begin, available, restored;
    int previous, strict, rc, actor, close_parent, applied_tail;
};
static void load_image(Span* a,Port* x,int lane) {
    x->actor=lane;
    Watch* w=a->w;
    if(a->result || a->done!=19 || a->remaining!=20 || a->count!=19 ||
       a->id!=x->previous || w->m->nu!=6 || x->live[0]!=a->last) { x->rc=1; return; }
    mjData* d=const_cast<mjData*>(w->d);
    double oldctrl[6],prev[18];
    std::memcpy(oldctrl,d->ctrl,sizeof oldctrl);
    for(int i=0;i<6;++i) {
        if(!std::isfinite(x->input[i]) || std::abs(x->input[i])>w->torque[i] ||
           w->ctrl[i]<0 || w->ctrl[i]>=6 || oldctrl[w->ctrl[i]]!=a->command[i] ||
           a->command[i]!=a->last[i]) {x->rc=2;return;}
    }
    for(int i=6;i<18;++i)if(!std::isfinite(x->input[i])) {x->rc=3;return;}
    constexpr int count[]={6,6,3,3}, offset[]={0,6,12,15};
    for(int i=0;i<4;i++)std::memcpy(prev+offset[i],x->live[i],count[i]*sizeof(double));
    x->ready=nanosec();
    if(x->deadline)wait_release(x->deadline-250000+1);
    x->begin=nanosec();
    if(x->strict && x->begin>x->deadline){x->rc=4;return;}
    std::memcpy(x->live[1],x->input+6,6*sizeof(double));
    for(int i=0;i<6;++i)d->ctrl[w->ctrl[i]]=x->input[i];
    for(int i : {0,2,3})std::memcpy(x->live[i],x->input+offset[i],count[i]*sizeof(double));
    std::atomic_thread_fence(std::memory_order_seq_cst);
    std::memcpy(x->ctrl,d->ctrl,sizeof oldctrl);
    for(int i=0;i<4;i++)std::memcpy(x->output+offset[i],x->live[i],count[i]*sizeof(double));
    x->available=nanosec();
    std::memcpy(d->ctrl,oldctrl,sizeof oldctrl);
    for(int i=0;i<4;i++)std::memcpy(x->live[i],prev+offset[i],count[i]*sizeof(double));
    std::atomic_thread_fence(std::memory_order_seq_cst);
    x->rc=0;
    if(std::memcmp(d->ctrl,oldctrl,sizeof oldctrl))x->rc=5;
    for(int i=0;i<4;i++)if(std::memcmp(prev+offset[i],x->live[i],count[i]*sizeof(double)))x->rc=5;
    if(std::memcmp(x->input,x->output,sizeof x->input))x->rc=6;
    for(int i=0;i<6;++i)if(x->ctrl[w->ctrl[i]]!=x->input[i])x->rc=6;
    x->restored=nanosec();
    // Only the already-authorized final step of the OLD input. No Python
    // work is logically required between restoring the actuator and this step.
    if(x->close_parent && !x->rc && (!x->strict || x->available<=x->deadline)){
        Span tail=*a;
        tail.remaining=tail.count=1;
        tail.records+=19*65;tail.clock+=19*3;
        if(tail.release)tail.release+=19*250000;
        execute_span(&tail);
        a->done+=tail.done;a->count++;a->result=tail.result;
        x->applied_tail=tail.done;
    }
}
extern "C" int sizeof_port(){return sizeof(Port);}
