// Intra-span, no release or actuator change, same plant and only after
// a complete forward pass. Keep native position and velocity validity checks.
static long long edges_reused=0, edges_checked=0, edges_full=0;
static bool begin_interval(mjModel* m,mjData* d,int i) {
    if(i==0 || m->nplugin || m->nsensor || m->opt.enableflags || m->opt.integrator!=mjINT_IMPLICITFAST ||
       d->nefc || d->ncon || mjcb_control || mjcb_passive || mjcb_sensor || mjcb_contactfilter ||
       mjcb_act_dyn || mjcb_act_gain || mjcb_act_bias){
        ++edges_full;mj_step1(m,d);return true;
    }
    // A single native owner, same constant input. All previous poststep
    // loads and the sensor-independent forward solve have already finished.
    int c=d->warning[mjWARN_BADQPOS].number,v=d->warning[mjWARN_BADQVEL].number;
    mj_checkPos(m,d);mj_checkVel(m,d);
    if(d->warning[mjWARN_BADQPOS].number!=c || d->warning[mjWARN_BADQVEL].number!=v)return false;
#ifdef CHECK_REUSE
    if(!ref_counts.oracle || !mj_copyData(ref_counts.oracle,m,d))return false;
    mj_step1(m,ref_counts.oracle);
    if(!identical_pass(m,d,ref_counts.oracle))return false;
    ++edges_checked;
#endif
    ++edges_reused;
    return true;
}
extern "C" long long joined_stats(int k){return k==0?edges_reused:k==1?edges_checked:edges_full;}
