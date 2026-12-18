// Optional in the private frozen simulation. Only the final redundant forward
// pass is specialized. Keep mj_step1, mj_step2, both applied loads and every check.
struct ReuseCount {
    long long same=0, fallback=0, mismatches=0;
    mjData* oracle=nullptr;
};
static ReuseCount ref_counts;
static bool identical_pass(const mjModel* m,const mjData* x,const mjData* y){
    if(x->time!=y->time || x->nefc!=y->nefc || x->ncon!=y->ncon)return false;
#define SAME_FIELD(f,n) if((n)>0 && std::memcmp(x->f,y->f,(n)*sizeof(*x->f)))return false
    SAME_FIELD(qpos,m->nq);SAME_FIELD(qvel,m->nv);SAME_FIELD(qacc,m->nv);
    SAME_FIELD(qacc_warmstart,m->nv);SAME_FIELD(ctrl,m->nu);SAME_FIELD(qfrc_applied,m->nv);
    SAME_FIELD(qfrc_bias,m->nv);SAME_FIELD(qfrc_passive,m->nv);SAME_FIELD(qfrc_actuator,m->nv);
    SAME_FIELD(qfrc_smooth,m->nv);SAME_FIELD(qfrc_constraint,m->nv);SAME_FIELD(qacc_smooth,m->nv);
    SAME_FIELD(site_xpos,3*m->nsite);SAME_FIELD(site_xmat,9*m->nsite);
    SAME_FIELD(geom_xpos,3*m->ngeom);SAME_FIELD(geom_xmat,9*m->ngeom);
    SAME_FIELD(xpos,3*m->nbody);SAME_FIELD(xmat,9*m->nbody);SAME_FIELD(cvel,6*m->nbody);
    SAME_FIELD(efc_force,x->nefc);SAME_FIELD(efc_pos,x->nefc);SAME_FIELD(efc_vel,x->nefc);
    SAME_FIELD(actuator_force,m->nu);SAME_FIELD(sensordata,m->nsensordata);
    SAME_FIELD(energy,2);SAME_FIELD(qM,m->nM);
#undef SAME_FIELD
    return true;
}
static bool finish_dynamics(mjModel* m,mjData* d){
    if(m->nsensor||m->nplugin||mjcb_control||mjcb_passive||mjcb_sensor||
       (m->opt.enableflags & mjENBL_ENERGY)){
        ++ref_counts.fallback;
        mj_forward(m, d);return true;
    }
    // Position and velocity stages were just run, and since then the
    // only mjData field written has been qfrc_applied.
#ifdef CHECK_REUSE
    if(!ref_counts.oracle)ref_counts.oracle=mj_makeData(m);
    if(!ref_counts.oracle || !mj_copyData(ref_counts.oracle,m,d))return false;
    mj_forward(m,ref_counts.oracle);
#endif
    mj_forwardSkip(m,d,mjSTAGE_VEL,0);
#ifdef CHECK_REUSE
    if(!identical_pass(m,d,ref_counts.oracle)){++ref_counts.mismatches;return false;}
#endif
    ++ref_counts.same;
    return true;
}
extern "C" long long refresh_stats(int i){
    if(i==0)return ref_counts.same;
    if(i==1)return ref_counts.fallback;
    return ref_counts.mismatches;
}
extern "C" void discard_debug_data(){
    if(ref_counts.oracle){mj_deleteData(ref_counts.oracle);ref_counts.oracle=nullptr;}
}
