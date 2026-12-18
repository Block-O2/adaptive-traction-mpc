// One physical lane, one bounded span of the ALREADY committed input. No command output.
#include "native_watch.cpp"
#include <atomic>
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
// FUNCTIONS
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
extern "C" void execute_span(Span* a){
    Watch* w=a->w;
    auto m=const_cast<mjModel*>(w->m);auto d=const_cast<mjData*>(w->d);
    a->done=0;a->result=-99;
    if (m->nq!=8||m->nv!=8||m->opt.timestep!=0.00025||a->count<1||a->count>a->remaining||a->remaining>20)return;
    for(int i=0;i<a->count;i++){
        auto r=a->records+65*i;auto t=a->clock+3*i;
        t[0]=a->release?a->release+i*250000:0;
        wait_release(t[0]);
        t[1]=nanosec();
        for(int j=0;j<6;++j)if(d->ctrl[w->ctrl[j]]!=a->command[j]||a->last[j]!=a->command[j]){
            a->result=-1;return;
        }
        d->eq_active[w->weld]=0;mj_step1(m,d);
        step_soft(m,d,w->hq[0],w->hq[1],w->hv[0],w->hv[1],a->c->soft);
        if(!loads(a->c,m,d,a->rs,a->hs,a->force,r)){a->result=-2;return;}
        mj_step2(m,d);a->done++;
        d->eq_active[w->weld]=0;mj_fwdPosition(m,d);mj_fwdVelocity(m,d);
        step_soft(m,d,w->hq[0],w->hq[1],w->hv[0],w->hv[1],a->c->soft);
        if(!loads(a->c,m,d,a->rs,a->hs,a->force,r)){a->result=-3;return;}
        mj_forward(m,d);
        for(int j=0;j<6;j++)r[59+j]=d->qacc[w->rv[j]];
        int rc=monitor_once(w,r,a->id,r+31,a->command,a->last);
        t[2]=nanosec();
        if(rc!=0){a->result=rc;return;}
    }
    a->result=0;
}
// No queue. The owner may submit one span. join() is mandatory before the
// next access to mjData. A separate model is never used to predict a write.
#include "native_port.cpp"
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
