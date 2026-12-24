// Same five geometries, state and actuation limits as ScientificGuard.physical.
// Does not step or own the model. Near floating-point decisions fall back to the
// original implementation on the very same state. No reduced-precision math.
#include <mujoco/mujoco.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
struct Watch {
    const mjModel* m;
    const mjData* d;
    int g[5], ctrl[6], rq[6], rv[6], hq[2], hv[2], joints[6];
    int bed, weld;
    double rvel[6], torque[6], qmin[2], qmax[2], speed[2], accel[2], force, moment;
};
extern "C" int monitor_once(const Watch* w, double* r, double owner,
             const double* wrench, const double* expected,const double* last) {
    const mjModel* m=w->m;
    const mjData* d=w->d;
    if (d->ncon || d->eq_active[w->weld]) return 1;
    r[0]=d->time; r[1]=owner;
    for (int i=0;i<5;++i) {
        int id=w->g[i];
        double z=d->geom_xmat[9*id+8];
        const double* s=m->geom_size+id*3;
        double scale=m->geom_type[id]==mjGEOM_CAPSULE?1.:std::sqrt(std::max(0.,1.-z*z));
        double gap=d->geom_xpos[3*id+2]-d->geom_xpos[3*w->bed+2]-s[1]*std::abs(z)-s[0]*scale;
        r[i+2]=gap;
        if (!(gap>1.e-10)) return 1;
    }
    for (int i=0;i<6;++i) {
        const double* range=m->jnt_range+2*w->joints[i];
        double u=d->ctrl[w->ctrl[i]],q=d->qpos[w->rq[i]],v=d->qvel[w->rv[i]];
        if(u!=expected[i]||u!=last[i])return -1;
        if(q<range[0]||q>range[1]||std::abs(v)>w->rvel[i]||std::abs(u)>w->torque[i])return 1;
        r[7+i]=u;r[13+i]=q;r[19+i]=v;r[31+i]=wrench[i];
    }
    for (int i=0;i<2;++i) {
        double q=d->qpos[w->hq[i]],v=d->qvel[w->hv[i]],a=d->qacc[w->hv[i]];
        if (q<w->qmin[i]||q>w->qmax[i]||std::abs(v)>w->speed[i]||std::abs(a)>w->accel[i])return 1;
        r[25+i]=q;r[27+i]=v;r[29+i]=a;
    }
    for(int j=0;j<37;++j)if(!std::isfinite(r[j]))return 1;
    for(int j=0;j<6;j+=3){
        const double* f=wrench+j;
        double mag=std::sqrt(f[0]*f[0]+f[1]*f[1]+f[2]*f[2]);
        if(!(mag<(j==0?w->force:w->moment)-1.e-10))return 1;
    }
    return 0;
}
extern "C" int check_layout(int bytes){return bytes==(int)sizeof(Watch)&&sizeof(mjtNum)==8&&mj_version()==mjVERSION_HEADER;}
