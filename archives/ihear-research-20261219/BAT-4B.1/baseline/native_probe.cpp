// Attribution builds only. The sole physical writer appends from the lane
// or from a synchronous join after the exclusivity barrier. No progress
// reads these counters and there is no allocation in the loop.
#include <sys/resource.h>
static Int meter[100000][15];
static int meter_n=0;
static inline void sample_who(Int *p){
    timespec ts; struct rusage u{};
    // Thread CPU excludes elapsed time when a ready thread does not run.
    if(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&ts)||getrusage(RUSAGE_THREAD,&u)){
        p[0]=-1;return;
    }
    p[0]=ts.tv_sec*1000000000LL+ts.tv_nsec;p[1]=u.ru_nvcsw;p[2]=u.ru_nivcsw;
    p[3]=u.ru_minflt;p[4]=u.ru_majflt;
    p[5]=sched_getcpu();
}
extern "C" int schedule_data(Int* dst,int n){
    if(n<meter_n)return -1;
    std::memcpy(dst,meter,meter_n*sizeof(*meter));
    return meter_n;
}
