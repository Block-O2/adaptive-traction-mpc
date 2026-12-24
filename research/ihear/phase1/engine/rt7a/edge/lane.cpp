// One physical lane, one bounded span of the ALREADY committed input. No command output.
#include "native_watch.cpp"
#include <atomic>
// RT7a numeric helpers compiled in this translation unit.
#include <cerrno>
#include <ctime>
#include <thread>
#include <condition_variable>
#include <mutex>
#include <sched.h>
using Int=long long;
extern "C" {
double scipy_cblas_ddot64_(Int,const double*,Int,const double*,Int);
void scipy_cblas_dgemm64_(int,int,int,Int,Int,Int,double,const double*,Int,const double*,Int,double,double*,Int);
void scipy_cblas_dgemv64_(int,int,Int,Int,double,const double*,Int,const double*,Int,double,double*,Int);
}
static double dot(const double* a,const double* b,int n){return scipy_cblas_ddot64_(n,a,1,b,1);}
static void mv(const double* a,const double* x,double* y,bool trans=false){
    scipy_cblas_dgemv64_(101,trans?112:111,3,3,1.,a,3,x,1,0.,y,1);
}
static void matrix_product(const double* a,const double* b,double* out,bool ta,bool tb){
    scipy_cblas_dgemm64_(101,ta?112:111,tb?112:111,3,3,3,1.,a,3,b,3,0.,out,3);
}
struct Constants { double k[3],d[3],rest[3],R0[9],kr,dr,soft[8]; };
static double (* volatile scalar_power)(double,double)=std::pow;

static void cross(const double* a,const double* b,double* o){o[0]=a[1]*b[2]-a[2]*b[1];o[1]=a[2]*b[0]-a[0]*b[2];o[2]=a[0]*b[1]-a[1]*b[0];}

static void soft_limit_value(const double* q,const double* dq,const double* p,double* torque){
 for(int i=0;i<2;i++){
  double lower=(p[i]+p[4])-p[5],upper=(p[i+2]-p[4])+p[5];torque[i]=0.;
  if(q[i]<lower){double z=(lower-q[i])/p[4];torque[i]=p[6]*scalar_power(z,3.);torque[i]+=(p[7]*scalar_power(z,2.))*((-dq[i]<0.)?0.:-dq[i]);}
  else if(q[i]>upper){double z=(q[i]-upper)/p[4];torque[i]=(-p[6])*scalar_power(z,3.);torque[i]-=(p[7]*scalar_power(z,2.))*((dq[i]<0.)?0.:dq[i]);}
 }
}

static void step_soft(mjModel* m,mjData* d,int q0,int q1,int v0,int v1,const double* p){
 double q[]={d->qpos[q0],d->qpos[q1]},v[]={d->qvel[v0],d->qvel[v1]},out[2];soft_limit_value(q,v,p,out);
 for(int i=0;i<m->nv;i++)d->qfrc_applied[i]=0.;d->qfrc_applied[v0]=out[0];d->qfrc_applied[v1]=out[1];
}

static bool rotation_interior(const double* R){
 for(int i=0;i<3;i++)for(int j=0;j<3;j++){double v=0.;for(int n=0;n<3;n++)v+=R[i*3+n]*R[j*3+n];if(!std::isfinite(v)||std::abs(v-(i==j?1.:0.))>1e-14)return false;}
 double det=R[0]*(R[4]*R[8]-R[5]*R[7])-R[1]*(R[3]*R[8]-R[5]*R[6])+R[2]*(R[3]*R[7]-R[4]*R[6]);return det>.99;
}

static bool theta_inner(const double* R,double* theta) {
 if(!rotation_interior(R))return false;
 double decisions[]={R[0],R[4],R[8],(R[0]+R[4])+R[8]},q[4];int choice=0;for(int i=1;i<4;i++)if(decisions[i]>decisions[choice])choice=i;
 if(choice==3){q[0]=R[7]-R[5];q[1]=R[2]-R[6];q[2]=R[3]-R[1];q[3]=1.+decisions[3];}
 else{int i=choice,j=(i+1)%3,k=(j+1)%3;q[i]=(1.-decisions[3])+2.*R[i*3+i];q[j]=R[j*3+i]+R[i*3+j];q[k]=R[k*3+i]+R[i*3+k];q[3]=R[k*3+j]-R[j*3+k];}
 double norm=std::sqrt(((q[0]*q[0]+q[1]*q[1])+q[2]*q[2])+q[3]*q[3]);for(int i=0;i<4;i++)q[i]/=norm;
 if(q[3]<0.||(q[3]==0.&&(q[0]<0.||(q[0]==0.&&(q[1]<0.||(q[1]==0.&&q[2]<0.))))))for(int i=0;i<4;i++)q[i]*=-1.;
 double vectornorm=std::sqrt((q[0]*q[0]+q[1]*q[1])+q[2]*q[2]);double angle=2.*std::atan2(vectornorm,q[3]),scale;
 if(angle<=1e-3){double a2=angle*angle;scale=(2.+a2/12.)+((7.*a2)*a2)/2880.;}else scale=angle/std::sin(angle/2.);
 double v[]={scale*q[0],scale*q[1],scale*q[2]};
 std::memcpy(theta,v,3*sizeof(double));return true;
}
static bool loads(Constants* c,mjModel* m,mjData* d,int rs,int hs,double* force_buf,double* row){
 double state[36];int sites[]={rs,hs};
 for(int i=0;i<2;i++){double* o=state+i*18;std::memcpy(o,d->site_xpos+sites[i]*3,3*sizeof(double));std::memcpy(o+3,d->site_xmat+sites[i]*9,9*sizeof(double));mj_objectVelocity(m,d,mjOBJ_SITE,sites[i],o+12,0);}
 auto rp=state;auto rr=state+3;auto rw=state+12;auto rv=state+15;auto hp=state+18;auto rh=state+21;auto hw=state+30;auto hv=state+33;
 double r[3],x[3],u[3],omega[3],temp[3],wxr[3],A[9],B[9];for(int i=0;i<3;i++)r[i]=rp[i]-hp[i];mv(rh,r,x,true);for(int i=0;i<3;i++)x[i]-=c->rest[i];cross(hw,r,wxr);for(int i=0;i<3;i++)temp[i]=(rv[i]-hv[i])-wxr[i];mv(rh,temp,u,true);for(int i=0;i<3;i++)temp[i]=rw[i]-hw[i];mv(rh,temp,omega,true);
 matrix_product(rh,rr,A,true,false);matrix_product(A,c->R0,B,false,true);
 double theta[3];if(!theta_inner(B,theta))return false;
 double force[3],couple[3],transport[3],human[6],robot[6],hvel[6],rvel[6],kx[3],du[3],ku[3];
 for(int i=0;i<3;i++){temp[i]=c->k[i]*x[i]+c->d[i]*u[i];kx[i]=c->k[i]*x[i];du[i]=c->d[i]*u[i];ku[i]=c->k[i]*u[i];}mv(rh,temp,force);
 for(int i=0;i<3;i++)temp[i]=c->kr*theta[i]+c->dr*omega[i];mv(rh,temp,couple);cross(r,force,transport);
 for(int i=0;i<3;i++){human[i]=force[i];human[i+3]=couple[i]+transport[i];robot[i]=-force[i];robot[i+3]=-couple[i];hvel[i]=hv[i];hvel[i+3]=hw[i];rvel[i]=rv[i];rvel[i+3]=rw[i];}
 double scalars[]={.5*(dot(x,kx,3)+c->kr*dot(theta,theta,3)),dot(u,du,3)+c->dr*dot(omega,omega,3),dot(human,hvel,6)+dot(robot,rvel,6),dot(x,ku,3)+c->kr*dot(theta,omega,3)};

 std::memcpy(row+31,human,sizeof(human));
 std::memcpy(row+37,x,sizeof(x));std::memcpy(row+40,u,sizeof(u));
 std::memcpy(row+43,theta,sizeof(theta));std::memcpy(row+46,omega,sizeof(omega));
 std::memcpy(row+49,robot,sizeof(robot));std::memcpy(row+55,scalars,sizeof(scalars));
 for(int i=0;i<m->nv;i++)force_buf[i]=0.;
 mj_applyFT(m,d,human,human+3,d->site_xpos+hs*3,m->site_bodyid[hs],force_buf);
 mj_applyFT(m,d,robot,robot+3,d->site_xpos+rs*3,m->site_bodyid[rs],force_buf);
 for(int i=0;i<m->nv;i++)d->qfrc_applied[i]+=force_buf[i];return true;
}

static inline Int nanosec(){
    timespec ts;clock_gettime(CLOCK_MONOTONIC,&ts);return ts.tv_sec*1000000000LL+ts.tv_nsec;
}
static void wait_release(Int t) {
    if(t==0)return;
    Int dt=t-nanosec();
    if(dt>130000) {
        const Int q=t-95000;
        timespec goal={q/1000000000LL,q%1000000000LL};
        while(clock_nanosleep(CLOCK_MONOTONIC,TIMER_ABSTIME,&goal,nullptr)==EINTR){}
    }
    while(nanosec()<t)std::atomic_signal_fence(std::memory_order_seq_cst);
}
struct Span {
    Watch* w;Constants* c;double* force;int rs,hs;
    int count,remaining,id;const double *command,*last;
    double *records;Int *clock;Int release;int done,result;
};
extern "C" int sizes(int n,int m){return n==(int)sizeof(Span)&&m==(int)sizeof(Constants);}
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

extern "C" void execute_span(Span* a){
    Watch* w=a->w;
    auto m=const_cast<mjModel*>(w->m);auto d=const_cast<mjData*>(w->d);
    a->done=0;a->result=-99;
    if (m->nq!=8||m->nv!=8||m->opt.timestep!=0.00025||a->count<1||a->count>a->remaining||a->remaining>20)return;
    for(int i=0;i<a->count;i++){
        auto r=a->records+65*i;auto t=a->clock+3*i;
        t[0]=a->release?a->release+i*250000:0;
        Int due=t[0];
        if(a->count==19 && due && i<18){
            int end=i+(1-1-i%1);
            due=a->release+250000*end;
            if(end>17 || due<t[0]) { a->result=-61;return; }
        }
        if(due && a->count==19 && a->remaining==20 && i>=15) {
            while(nanosec()<due) {
                __builtin_ia32_pause();
                std::atomic_signal_fence(std::memory_order_seq_cst);
            }
        } else wait_release(due);
        t[1]=nanosec();
        for(int j=0;j<6;++j)if(d->ctrl[w->ctrl[j]]!=a->command[j]||a->last[j]!=a->command[j]){
            a->result=-1;return;
        }
        d->eq_active[w->weld]=0;if(!begin_interval(m,d,i)){a->result=-48;return;}
        step_soft(m,d,w->hq[0],w->hq[1],w->hv[0],w->hv[1],a->c->soft);
        if(!loads(a->c,m,d,a->rs,a->hs,a->force,r)){a->result=-2;return;}
        mj_step2(m,d);a->done++;
        d->eq_active[w->weld]=0;mj_fwdPosition(m,d);mj_fwdVelocity(m,d);
        step_soft(m,d,w->hq[0],w->hq[1],w->hv[0],w->hv[1],a->c->soft);
        if(!loads(a->c,m,d,a->rs,a->hs,a->force,r)){a->result=-3;return;}
        if(!finish_dynamics(m,d)){a->result=-47;return;}
        for(int j=0;j<6;j++)r[59+j]=d->qacc[w->rv[j]];
        int rc=monitor_once(w,r,a->id,r+31,a->command,a->last);
        t[2]=nanosec();
        if(rc!=0){a->result=rc;return;}
    }
    a->result=0;
}
// No queue. The owner may submit one span. join() is mandatory before the
// next access to mjData. A separate model is never used to predict a write.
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
    if(x->deadline) {
        const Int earliest=x->deadline-250000+1;
        if (earliest-x->ready>250000)wait_release(earliest);
        else while(nanosec()<earliest)std::atomic_signal_fence(std::memory_order_seq_cst);
    }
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

struct Lane {
    Port* port=nullptr;
    std::mutex mut;
    std::condition_variable cv;
    Span* job=nullptr;
    bool quit=false;
    std::thread thread;
    explicit Lane(int core):thread([this,core]{
        if(core>=0&&core<CPU_SETSIZE){
            cpu_set_t set;CPU_ZERO(&set);CPU_SET(core,&set);
            pthread_setaffinity_np(pthread_self(),sizeof(set),&set);
        }
        std::unique_lock<std::mutex> g(mut);
        while(true) {
            cv.wait(g,[this]{return quit||job;});
            if(quit)break;
            auto p=job;
            g.unlock();execute_span(p);g.lock();
            if(port){
                g.unlock();load_image(p,port,1);g.lock();
                port=nullptr;
            }
            job=nullptr;cv.notify_one();
        }
    }){}
    ~Lane(){
        {std::unique_lock<std::mutex> g(mut);quit=true;cv.notify_one();}
        thread.join();
    }
};
extern "C" Lane* open_span(int core){try{return new Lane(core);}catch(...){return nullptr;}}
extern "C" int one_span(Lane* l,Span* a){
    std::lock_guard<std::mutex> g(l->mut);
    if(l->job||l->quit)return 0;
    l->job=a;l->cv.notify_one();return 1;
}
extern "C" void join_span(Lane* l){
    std::unique_lock<std::mutex> g(l->mut);
    l->cv.wait(g,[l]{return !l->job;});
}
// Only the joining thread can offer an image. It cannot return before the
// port is idle, including a join that races with the last completed old step.
extern "C" int join_with_port(Lane* l,Span* a,Port* x){
    std::unique_lock<std::mutex> g(l->mut);
    if(l->quit || l->port || (l->job && l->job!=a))return 0;
    if(l->job) {
        l->port=x;
        l->cv.wait(g,[l]{return !l->job;});
    } else {
        load_image(a,x,0);
    }
    return 1;
}
extern "C" void close_span(Lane* l){delete l;}

extern "C" int arm_if_working(Lane* l,Span* a,Port* x){
    std::lock_guard<std::mutex> g(l->mut);
    if(l->quit || l->port || (l->job && l->job!=a))return -1;
    if(l->job){ l->port=x;return 1; }
    return 0;
}

// All buffers belong to the main thread. No plant state, clock or actuator access.
// Same Hamilton rotvec conversion, BLAS operations and fixed point order as RT6.
static void rot3(const double* v,double* out){
 double n=std::sqrt((v[0]*v[0]+v[1]*v[1])+v[2]*v[2]);
 double s=n<=1.e-3 ? (0.5-n*n/48.+(n*n)*(n*n)/3840.) : std::sin(n/2.)/n;
 double x=s*v[0],y=s*v[1],z=s*v[2],w=std::cos(n/2.);
 out[0]=x*x-y*y-z*z+w*w; out[1]=2*(x*y-z*w); out[2]=2*(x*z+y*w);
 out[3]=2*(x*y+z*w); out[4]=y*y-x*x-z*z+w*w; out[5]=2*(y*z-x*w);
 out[6]=2*(x*z-y*w); out[7]=2*(y*z+x*w); out[8]=-x*x-y*y+z*z+w*w;
}
extern "C" int invert_c(const double* b,double dt,int count,double* o){
 auto k=b,d=b+3,x0=b+6,t0=b+9,xp=b+14,tp=b+17,F=b+20,M=b+23,rp=b+26,rr=b+29,rv=b+38,rw=b+41;
 if(!(dt>0.)||count<1||count>64)return 0;
 double kr=b[12],dr=b[13],tmp[3],rel[9],f[3],mm[3],r[3],cr[3];
 double *x=o,*v=o+3,*t=o+6,*a=o+9,*p=o+12,*R=o+15,*u=o+24,*w=o+27;
 std::copy_n(tp,3,t);
 for(int j=0;j<=count;++j){
  for(int i=0;i<3;++i)tmp[i]=t[i]+t0[i];
  rot3(tmp,rel);matrix_product(rr,rel,R,false,true);
  if(j==count)break;
  mv(R,F,f,true);
  for(int i=0;i<3;++i){
   x[i]=(f[i]+d[i]*xp[i]/dt+k[i]*x0[i])/(k[i]+d[i]/dt);
   v[i]=(x[i]-xp[i])/dt;tmp[i]=x[i]+x0[i];
  }
  mv(R,tmp,r);cross(r,F,cr);
  for(int i=0;i<3;++i)tmp[i]=M[i]-cr[i];
  mv(R,tmp,mm,true);
  for(int i=0;i<3;++i){
   t[i]=(mm[i]+dr*tp[i]/dt+kr*t0[i])/(kr+dr/dt);
   a[i]=(t[i]-tp[i])/dt;
  }
 }
 for(int i=0;i<3;++i)tmp[i]=x[i]+x0[i];
 mv(R,tmp,r);mv(R,a,tmp);
 for(int i=0;i<3;++i){w[i]=rw[i]-tmp[i];p[i]=rp[i]-r[i];}
 cross(w,r,cr);mv(R,v,tmp);
 for(int i=0;i<3;++i)u[i]=rv[i]-cr[i]-tmp[i];
 for(int i=0;i<30;++i)if(!std::isfinite(o[i]))return 0;
 return 1;
}
// Evaluate the identical 4x2 quadratic extrema in caller-owned storage.
extern "C" void extrema_c(double* b,double dt){
 double *q=b,*v=b+2,*a=b+4,*rows=b+6,*ev=b+14;
 for(int j=0;j<2;++j){
  rows[j]=q[j];rows[6+j]=q[j]+(v[j]+.5*a[j]*dt)*dt;
  ev[j]=v[j]+a[j]*dt;
  double t=a[j]==0.?0.:std::clamp(-v[j]/a[j],0.,dt);
  for(int i=0;i<2;++i)rows[2+2*j+i]=q[i]+(v[i]+.5*t*a[i])*t;
 }
}
extern "C" int interior_c(const double* b){
 for(int i=0;i<43;++i)if(!std::isfinite(b[i]))return 0;
 // Outside the interior always evaluate the original predicates in order.
 for(int j=0;j<2;++j){
  for(int i=0;i<4;++i)if(b[6+i*2+j]<b[16+j*2]||b[6+i*2+j]>b[17+j*2])return 0;
  if(std::abs(b[14+j])>b[20+j]||std::abs(b[4+j])>b[22+j])return 0;
 }
 for(int i=0;i<4;++i){
  const double *w=b+24+3*i;
  if(!(std::sqrt(dot(w,w,3))<b[36+i%2]-1.e-10))return 0;
 }
 for(int i=38;i<43;++i)if(b[i]<0.)return 0;
 return 1;
}
