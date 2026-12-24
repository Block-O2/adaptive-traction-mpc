// BAT-4B.4-B. The 4B.4-A numerical path also returns supervisor and sensor evidence.
// No channel to a running plant. Robot kinematics uses a private model from MJB bytes.
#define PY_SSIZE_T_CLEAN
#define NPY_NO_DEPRECATED_API NPY_1_7_API_VERSION
#include <Python.h>
#include <numpy/arrayobject.h>
#include <mujoco/mujoco.h>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <memory>
#include <array>
#include <stdexcept>
using O=PyObject*;
using D=const double*;
using std::abs;
using std::max;
using std::min;
constexpr double T=.005;
constexpr char NAME[]="BAT4B4A.context1";
struct Failure {};
void check(bool ok,const char* why){
    if(!ok){ if(!PyErr_Occurred())PyErr_SetString(PyExc_ValueError,why); throw Failure{}; }
}
O item(O obj,int i){
    check(obj && PyTuple_CheckExact(obj) && i>=0 && i<PyTuple_GET_SIZE(obj),"TUPLE");
    return PyTuple_GET_ITEM(obj,i);
}
O field(O obj,const char* k){
    check(PyDict_CheckExact(obj),"DICT");
    O q=PyDict_GetItemString(obj,k); check(q,k); return q;
}
double scalar(O o){
    double x=PyFloat_AsDouble(o);
    check(!PyErr_Occurred() && std::isfinite(x),"SCALAR");
    return x;
}
bool finite_n(D a,int n){
    for(int i=0;i<n;++i)if(!std::isfinite(a[i]))return false;
    return true;
}
D read(O o,int n,int cols=0){
    check(PyArray_CheckExact(o),"ARRAY");
    auto a=(PyArrayObject*)o;
    check(PyArray_TYPE(a)==NPY_DOUBLE && PyArray_ISCARRAY_RO(a) && PyArray_ISNOTSWAPPED(a) &&
        PyArray_NDIM(a)==(cols?2:1) && PyArray_DIM(a,0)==n && (!cols || PyArray_DIM(a,1)==cols),"F64_LAYOUT");
    return (D)PyArray_DATA(a);
}
double* data(O x){return (double*)PyArray_DATA((PyArrayObject*)x);}
struct Context {
    mjModel* model=nullptr;
    mjData* robot=nullptr;
    O cfg=nullptr,fun=nullptr;
    O owner=nullptr;
    ~Context(){if(robot)mj_deleteData(robot);if(model&&!owner)mj_deleteModel(model);Py_XDECREF(owner);Py_XDECREF(cfg);Py_XDECREF(fun);}
};
void destroy(O obj){delete (Context*)PyCapsule_GetPointer(obj,NAME);}
O create(O,O args){
    O bytes,cfg,fun;
    if(!PyArg_ParseTuple(args,"O!O!O!",&PyBytes_Type,&bytes,&PyDict_Type,&cfg,&PyDict_Type,&fun))return nullptr;
    try{
        auto c=std::make_unique<Context>();
        mjVFS fs; mj_defaultVFS(&fs);
        int e=mj_addBufferVFS(&fs,"sensor.mjb",PyBytes_AS_STRING(bytes),int(PyBytes_GET_SIZE(bytes)));
        if(!e)c->model=mj_loadModel("sensor.mjb",&fs);
        mj_deleteVFS(&fs);
        auto m=c->model;
        check(m && m->nq==6 && m->nv==6 && m->nu==6 && m->nsite==1 && m->nplugin==0,"CR12_MODEL");
        c->robot=mj_makeData(m);check(c->robot,"CR12_DATA");
        c->cfg=PyDict_Copy(cfg);c->fun=PyDict_Copy(fun);check(c->cfg && c->fun,"BIND");
        O cap=PyCapsule_New(c.get(),NAME,destroy);check(cap,"CAPSULE");c.release();return cap;
    }catch(Failure&){return nullptr;}catch(...){return PyErr_NoMemory();}
}
// Retain the immutable robot and functions. Scratch mjData is generation-local.
O refresh(O,O args){
    O owner,cfg;
    if(!PyArg_ParseTuple(args,"OO!",&owner,&PyDict_Type,&cfg))return nullptr;
    auto parent=(Context*)PyCapsule_GetPointer(owner,NAME);
    if(!parent)return nullptr;
    try{
        auto c=std::make_unique<Context>();
        Py_INCREF(owner);c->owner=owner;c->model=parent->model;
        c->robot=mj_makeData(c->model);check(c->robot,"CR12_DATA");
        c->cfg=PyDict_Copy(cfg);c->fun=PyDict_Copy(parent->fun);check(c->cfg && c->fun,"BIND");
        O cap=PyCapsule_New(c.get(),NAME,destroy);check(cap,"CAPSULE");c.release();return cap;
    }catch(Failure&){return nullptr;}catch(...){return PyErr_NoMemory();}
}
// All temporaries are local to this call. Never lend an output view of a scratch buffer.
struct Pool {
    O a[384]; int used=0;
    ~Pool(){while(used)Py_DECREF(a[--used]);}
    O keep(O o){
        check(o,"KERNEL");
        if(used==384){Py_DECREF(o);check(false,"ARENA");}
        a[used++]=o;return o;
    }
    O array(int n,int m=0,D from=nullptr){
        npy_intp shape[]={n,m};
        auto v=keep(PyArray_SimpleNew(m?2:1,shape,NPY_DOUBLE));
        if(from)std::memcpy(data(v),from,sizeof(double)*n*(m?m:1));
        return v;
    }
    O vec(D z,int n){return array(n,0,z);}
    O number(double x){return keep(PyFloat_FromDouble(x));}
    O str(const char* x){return keep(PyUnicode_FromString(x));}
    O tr(O x){return keep(PyArray_Transpose((PyArrayObject*)x,nullptr));}
    O mm(O a,O b){return keep(PyNumber_MatrixMultiply(a,b));}
    double dot(D a,D b,int n){return scalar(mm(vec(a,n),vec(b,n)));}
    double norm(D a,int n){return std::sqrt(dot(a,a,n));}
    O difference(D a,D b,int n){
        O out=array(n);
        for(int i=0;i<n;++i)data(out)[i]=a[i]-b[i];
        return out;
    }
    O eye(int n){
        auto x=array(n,n);
        std::fill_n(data(x),n*n,0.);
        for(int j=0;j<n;++j)data(x)[j*(n+1)]=1.;
        return x;
    }
};
struct State {double q[2],v[2],a[2],w[6],pt[3];};
struct Wrench {D f,m,pt;};
struct Frame:Pool {
    Context& c;
    O inputs,result;
    int cursor=0;
    D beta,axes,limits,acc,vmax,rom,params,gains;
    double carry[8]={};
    Frame(Context& ctx,O in):c(ctx),inputs(in){
        result=keep(PyDict_New());
        beta=constant("beta",11);axes=constant("axes",3,3);
        acc=constant("acc",2);vmax=constant("vmax",2);rom=constant("rom",2,2);
        params=constant("params",22);gains=constant("gains",11);limits=constant("limits",6);
    }
    O cfg(const char* key){return field(c.cfg,key);}
    D constant(const char* key,int n,int k=0){return read(cfg(key),n,k);}
    O next(){return item(inputs,cursor++);}
    D get(int n,int m=0){return read(next(),n,m);}
    template<typename... Args> O invoke(const char* key,Args... args){
        O values[]={args...};
        O r=keep(PyObject_Vectorcall(field(c.fun,key),values,sizeof...(args),nullptr));
        // validate_rigid raises on failure and returns None on success.
        check(r!=Py_None || !std::strcmp(key,"rigid"),key);return r;
    }
    void save(const char* key,O value){check(!PyDict_SetItemString(result,key,value),key);}
    void save(const char* key,D value,int n){save(key,vec(value,n));}
    O cross(D a,D b){return invoke("cross",vec(a,3),vec(b,3));}
    O pose(D q){
        O x=invoke("pose",vec(q,2),cfg("hip"),cfg("origin"),cfg("px"),cfg("pz"),cfg("axis"),
                   cfg("length"),cfg("distance"),cfg("offset"));
        invoke("rigid",item(x,0),field(c.fun,"det"));
        return x;
    }
    O jac(D q){return invoke("jac",vec(q,2),cfg("px"),cfg("pz"),cfg("length"),cfg("distance"));}
    O mass(D q){
        double co=std::cos(q[1]),b=beta[1],d=beta[2];
        double m[]={beta[0]+2.*d*co,-(b+d*co),-(b+d*co),b};
        return array(2,2,m);
    }
    // Preserve the same regressor, matmul, soft limit and residual summation.
    O inverse(const State& x,D ddq){
        O reg=invoke("reg",vec(x.q,2),vec(x.v,2),vec(ddq,2));
        auto tau=mm(reg,cfg("beta"));
        D soft=constant("soft",5),lo=constant("lo",2),hi=constant("hi",2);
        for(int i=0;i<2;++i){
            double low=(lo[i]+soft[0])-soft[1],high=(hi[i]-soft[0])+soft[1];
            double t=0.;
            if(x.q[i]<low || x.q[i]>high){
                bool lower=x.q[i]<low;
                double z=(lower?low-x.q[i]:x.q[i]-high)/soft[0];
                t=(lower?soft[2]:-soft[2])*std::pow(z,3.);
                double damp=soft[3]*std::pow(z,2.)*max(lower?-x.v[i]:x.v[i],0.);
                t=lower?t+damp:t-damp;
            }
            data(tau)[i]-=t;
        }
        double state[]={x.q[0],x.q[1],x.v[0],x.v[1]};
        auto feat=invoke("features",vec(state,4),cfg("lo"),cfg("hi"),cfg("scale"));
        auto res=invoke("einsum",str("ij,...j->...i"),cfg("weights"),feat);
        for(int i=0;i<2;++i)data(tau)[i]+=std::clamp(data(res)[i],-soft[4],soft[4]);
        return tau;
    }
    O margins(O rows){
        D q=read(rows,7,2);
        O a=array(7),p=array(7),trigs=array(4,7);
        for(int i=0;i<7;++i){data(a)[i]=q[2*i];data(p)[i]=q[2*i]-q[2*i+1];}
        int j=0;
        for(auto v:{a,p})for(auto f:{"cos","sin"}){
            auto y=invoke(f,v);
            std::copy_n(data(y),7,data(trigs)+7*j++);
        }
        return invoke("margins",rows,trigs,cfg("params"));
    }
    O response(const State& x,D df,D dm){
        auto generalized=mm(tr(jac(x.q)),vec(df,3));
        double m=dot(axes+6,dm,3);
        data(generalized)[0]+=-m;data(generalized)[1]+=m;
        auto a=invoke("solve1",mass(x.q),generalized);
        for(int i=0;i<2;++i)data(a)[i]=x.a[i]+data(a)[i];
        return a;
    }
    O moment(const Wrench& u,D human){
        auto m=cross(data(difference(u.pt,human,3)),u.f);
        for(int i=0;i<3;++i)data(m)[i]=u.m[i]+data(m)[i];
        return m;
    }
    State advance(const State& x,Wrench old,Wrench u){
        auto m1=moment(old,x.pt),m2=moment(u,x.pt);
        auto df=difference(u.f,old.f,3),dm=difference(data(m2),data(m1),3);
        auto a=response(x,data(df),data(dm));
        State y{};
        for(int i=0;i<2;++i){
            y.a[i]=data(a)[i]; y.q[i]=x.q[i]+(x.v[i]+.5*y.a[i]*T)*T;y.v[i]=x.v[i]+y.a[i]*T;
        }
        for(int i=0;i<6;++i)y.w[i]=x.w[i]+(i<3?data(df)[i]:data(dm)[i-3]);
        return y;
    }
    O segment(const State& x,const State& y,O poses,D g,int start){
        D rad=constant("radius",5),q=read(poses,4,2);
        double vel[2],gap[5],bound[5];
        for(int i=0;i<2;++i)vel[i]=max(abs(x.v[i]),abs(y.v[i]));
        for(int i=0;i<5;++i){
            D a=g+i*7+start;
            gap[i]=*std::min_element(a,a+4);
            double sweep=(params[3]*vel[0]+rad[i]*max(abs(x.v[0]-x.v[1]),abs(y.v[0]-y.v[1])))*(T/2.);
            bound[i]=gap[i]-(i?sweep:0.);
        }
        check(finite_n(q,8)&&finite_n(y.a,2)&&finite_n(vel,2)&&finite_n(y.w,6)&&finite_n(bound,5),"NONFINITE");
        for(double z:bound)check(z>=0.,"CLEARANCE");
        for(int i=0;i<8;++i)check(q[i]>=rom[2*(i%2)] && q[i]<=rom[2*(i%2)+1],"ROM");
        for(int i=0;i<2;++i)check(vel[i]<=vmax[i],"VELOCITY");
        for(int i=0;i<2;++i)check(abs(y.a[i])<=acc[i],"ACCELERATION");
        check(norm(y.w,3)<=scalar(cfg("force")),"FORCE");
        check(norm(y.w+3,3)<=scalar(cfg("moment")),"MOMENT");
        return keep(PyTuple_Pack(8,vec(y.q,2),vec(y.v,2),vec(y.a,2),vec(y.w,6),poses,vec(gap,5),vec(bound,5),vec(vel,2)));
    }
    void predict(const State& x,Wrench old,Wrench cur,Wrench nxt,D tau0,D tau1,bool entry,D ref){
        for(auto t:{tau0,tau1})for(int i=0;i<6;++i)check(abs(t[i])<=limits[i],"TORQUE");
        check(finite_n(x.w,6),"NONFINITE");
        check(norm(x.w,3)<=scalar(cfg("force")),"MEASURED_FORCE");
        check(norm(x.w+3,3)<=scalar(cfg("moment")),"MEASURED_MOMENT");
        State y=advance(x,old,{cur.f,cur.m,nxt.pt});
        std::copy_n(read(item(pose(y.q),1),3),3,y.pt);
        State end=advance(y,cur,nxt);
        // P1 Delayed.poses is the original NumPy expression, not the bat6 path.
        O a=array(4,2);
        std::copy_n(x.q,2,data(a));
        for(int i=0;i<2;++i){
            double t=y.a[i]!=0.?std::clamp(-x.v[i]/y.a[i],0.,T):0.;
            for(int j=0;j<2;++j)data(a)[2+2*i+j]=x.q[j]+(x.v[j]+.5*t*y.a[j])*t;
        }
        std::copy_n(y.q,2,data(a)+6);
        auto b=invoke("poses",vec(y.q,2),vec(y.v,2),vec(end.a,2),vec(end.q,2),number(T));
        auto rows=array(7,2);
        std::copy_n(data(a),8,data(rows));std::copy_n(read(b,4,2)+2,6,data(rows)+8);
        D g=read(margins(rows),5,7);
        save("y",segment(x,y,a,g,0));
        save("z",segment(y,end,b,g,3));
        if(entry){
            D fractions=constant("reserve",2);
            for(int i=0;i<2;++i)check(abs(y.v[i]-ref[2+i])+vmax[i]*fractions[0]<=vmax[i],"PREDICTED_RESERVE");
            for(int i=0;i<2;++i)check(abs(y.a[i]-ref[4+i])+acc[i]*fractions[1]<=acc[i],"PREDICTED_RESERVE");
        }
    }
    void run();
    O clearance(const State&,D,D,D,D,D,double);
    O robot(D,D,D,D,D,D,D,D);
    O allocate(D,D,O&,O&,O&);
    O preview(O,O,O&);
    O allocate_wrench(O,O,D);
    O weights(O,double,double,D);
};

// Command-response history with receipt-duration weights. Rows are causal and newest last.
O Frame::weights(O history,double t,double dt,D pt){
    double start=t-dt,covered=0.,out[6]={};
    check(std::isfinite(start) && t>start && finite_n(pt,3),"finite positive causal response window required");
    check(PyTuple_CheckExact(history) && PyTuple_GET_SIZE(history)==4,"HISTORY_LAYOUT");
    auto stamp=[&](int j){return scalar(item(item(history,j),0));};
    check(stamp(0)<=start+1.e-10,"COMMAND_RESPONSE_WINDOW_NOT_COVERED");
    int first=3,count=0;
    while(first>0 && stamp(first)>start)--first;
    O rows=keep(PyList_New(0));
    for(int j=first;j<4;++j){
        double left=max(start,stamp(j)),right=min(t,j==3?t:stamp(j+1));
        if(right>left){
            double d=right-left,w=d/(t-start);
            auto row=item(history,j);
            Wrench old{read(item(row,1),3),read(item(row,2),3),read(item(row,3),3)};
            auto m=moment(old,pt);
            for(int i=0;i<3;++i){out[i]+=w*old.f[i];out[i+3]+=w*data(m)[i];}
            auto z=keep(Py_BuildValue("(idddO)",j,left,right,w,m));
            check(!PyList_Append(rows,z),"HISTORY"); ++count; covered+=d;
        }
        if(right>=t)break;
    }
    check(count && abs(covered-(t-start))<=1.e-10,"COMMAND_RESPONSE_WINDOW_NOT_COVERED");
    save("rows",rows);
    return vec(out,6);
}

O Frame::clearance(const State& x,D requested,D limit,D rot,D velocity,D angular,double tick){
    const double az=rot[6],half=params[7],radius=params[14];
    double gap=x.pt[2]-half*abs(az)-radius*std::sqrt(max(0.,1.-std::pow(az,2.)))-params[11];
    double axis[]={rot[0],rot[3],rot[6]};
    double azdot=data(cross(angular,axis))[2];
    double rate=velocity[2]+(-half*((az>0.)-(az<0.))+radius*az/std::sqrt(max(1.e-12,1.-az*az)))*azdot;
    O rows=array(7,2);
    constexpr double eps=1.e-5;
    for(int j=0;j<2;++j){
        for(int i=0;i<2;++i){
            double h=i==j?eps:0.;
            data(rows)[2*i+j]=x.q[j]+h; data(rows)[4+2*i+j]=x.q[j]-h;
        }
        data(rows)[8+j]=x.q[j]+eps*x.v[j];data(rows)[10+j]=x.q[j];data(rows)[12+j]=x.q[j]-eps*x.v[j];
    }
    D v=read(margins(rows),5,7)+14;
    double grad[]={(v[0]-v[2])/(2*eps),(v[1]-v[3])/(2*eps)};
    double curvature=(v[4]-2*v[5]+v[6])/(eps*eps);
    D opt=constant("options",3);
    double required=2.*(1.e-5-gap-opt[1]*rate)/std::pow(opt[1],2.)+opt[2];
    double shortfall=max(0.,required-dot(grad,requested,2)-curvature);
    O adjusted=vec(requested,2);double* a=data(adjusted);
    if(shortfall>0.){
        bool free[]={true,true};
        for(int i=0;i<2;++i)a[i]=std::clamp(a[i],-limit[i],limit[i]);
        for(int n=0;n<3;++n){
            double delta=required-dot(grad,a,2)-curvature;
            if(delta<=1.e-10)break;
            double dir[]={free[0]?grad[0]:0.,free[1]?grad[1]:0.};
            double d=dot(dir,dir,2);if(d<1.e-15)break;
            for(int i=0;i<2;++i){
                double u=a[i]+delta/d*dir[i];
                a[i]=std::clamp(u,-limit[i],limit[i]);
                free[i]&=!(abs(u)>limit[i]);
            }
        }
        // Keep the D half-space and both axis bounds. During release only,
        // redistribute the active correction along the constant-gap line.
        // M + m_min I regularizes near-singular effective inertia estimates.
        double t=tick*T/opt[1];
        if(t<5.){
            double u=std::max(0.,(t-3.)*.5);
            double blend=1.-u*u*u*(10.+u*(-15.+6.*u));
            D M=read(mass(x.q),2,2);
            double h[]={-grad[1],grad[0]};
            double b0=h[0]*(M[0]+.03)+h[1]*M[2];
            double b1=h[0]*M[1]+h[1]*(M[3]+.03);
            double curvature_mass=b0*h[0]+b1*h[1];
            if(curvature_mass>1.e-15){
                double shift=-(b0*(a[0]-requested[0])+b1*(a[1]-requested[1]))/curvature_mass;
                for(int i=0;i<2;++i)if(abs(h[i])>1.e-15){
                    double left=(-limit[i]-a[i])/h[i],right=(limit[i]-a[i])/h[i];
                    shift=std::clamp(shift,min(left,right),max(left,right));
                }
                double original=dot(grad,a,2);
                for(int i=0;i<2;++i){
                    a[i]+=blend*shift*h[i];
                    check(abs(a[i])<=limit[i]+1.e-10,"SUPPORT_BOX");
                }
                check(abs(dot(grad,a,2)-original)<=1.e-10,"SUPPORT_TANGENT");
            }
        }
    }
    auto u=inverse(x,a);
    auto b=std::memcmp(a,requested,2*sizeof(double))?inverse(x,requested):u;
    save("cf_delta",difference(data(u),data(b),2));
    double record[]={gap,rate,grad[0],grad[1],curvature,required,double(shortfall>0.),
                     double(dot(grad,a,2)+curvature>=required-1.e-8)};
    save("cf",record,8);
    return adjusted;
}

// Feed only the encoder sample to the private six-joint kinematic helper.
// The two mj_forward calls reproduce set_configuration and bias_torque_nm.
O Frame::robot(D q,D dq,D pos,D rot,D omega,D target,D target_rot,D human_rot){
    auto model=c.model;auto d=c.robot;
    D joint=constant("joint",6,2);
    for(int i=0;i<6;++i){
        check(q[i]>=joint[2*i] && q[i]<=joint[2*i+1],"configuration violates modeled CR12 joint limits");
        d->qpos[i]=q[i];d->qvel[i]=dq[i];
    }
    mj_forward(model,d);
    double raw[36]={};
    mj_jacSite(model,d,raw,raw+18,0);
    auto sr=array(3,3,d->site_xmat);
    invoke("rigid",sr,field(c.fun,"det"));
    auto shift=mm(sr,cfg("attachment"));
    D r=data(shift);
    double skew[]={0.,-r[2],r[1],r[2],0.,-r[0],-r[1],r[0],0.};
    O jac=array(6,6,raw);
    // Preserve the strided lower half of the original Fortran-order Jacobian.
    O f=keep(PyArray_NewCopy((PyArrayObject*)jac,NPY_FORTRANORDER));
    O slice=keep(PySlice_New(keep(PyLong_FromLong(3)),Py_None,Py_None));
    O lower=keep(PyObject_GetItem(f,slice));
    auto offset=mm(array(3,3,skew),lower);
    for(int i=0;i<18;++i)data(jac)[i]-=data(offset)[i];
    auto twist=mm(jac,vec(dq,6));
    invoke("rigid",array(3,3,human_rot),field(c.fun,"det"));
    invoke("rigid",array(3,3,rot),field(c.fun,"det"));
    check(finite_n(pos,3) && finite_n(omega,3) && finite_n(target,3) && finite_n(target_rot,9),"ROBOT_POSE");
    mj_forward(model,d);
    check(finite_n(d->qfrc_bias,6)&&finite_n(data(jac),36)&&finite_n(data(twist),3),"ROBOT_MECHANICS");
    save("twist",twist);
    save("bias",d->qfrc_bias,6);
    O fp=array(3),fv=array(3),rp=array(3),rv=array(3),before=array(3),after=array(3),delta=array(3);
    for(int i=0;i<3;++i){
        double p=gains[0]*(target[i]-pos[i])+carry[i],v=gains[1]*(0.-data(twist)[i]);
        double z=p+v,h=std::clamp(z,-gains[7],gains[7]),scale=abs(z)>1.e-15?h/z:1.;
        data(rp)[i]=p;data(rv)[i]=v;data(before)[i]=z;data(after)[i]=h;data(delta)[i]=h-z;
        data(fp)[i]=p*scale;data(fv)[i]=h-data(fp)[i];
    }
    auto rotation=invoke("rotation",mm(array(3,3,target_rot),tr(array(3,3,rot))));
    auto mo=keep(PyObject_CallMethod(rotation,"as_rotvec",nullptr)),mw=array(3);
    for(int i=0;i<3;++i){data(mo)[i]=data(mo)[i]*gains[2]+carry[3+i];data(mw)[i]=gains[3]*(0.-omega[i]);}
    auto prod=mm(jac,tr(jac));
    O damp=eye(6);
    for(int i=0;i<36;++i)data(prod)[i]+=gains[6]*data(damp)[i];
    auto pinv=mm(tr(jac),invoke("inv",prod));
    auto null=mm(pinv,jac);
    for(int i=0;i<36;++i)data(null)[i]=data(damp)[i]-data(null)[i];
    auto posture=array(6);
    D neutral=constant("neutral",6);
    for(int i=0;i<6;++i)data(posture)[i]=gains[4]*(neutral[i]-q[i])-gains[5]*dq[i];
    auto base=mm(tr(null),posture);
    for(int i=0;i<6;++i)data(base)[i]=d->qfrc_bias[i]+data(base)[i];
    return keep(PyTuple_Pack(11,fp,fv,rp,rv,before,after,delta,mo,mw,jac,base));
}

O Frame::allocate(D q,D off,O& b,O& null,O& world){
    auto map=mm(tr(jac(q)),cfg("basis"));
    D mat=read(map,2,2);
    double values[]={mat[0],mat[1],-1.,mat[2],mat[3],1.};
    b=array(2,3,values);
    null=cross(values,values+3);
    double len=norm(data(null),2);check(len>1.e-15,"sagittal allocation null vector is degenerate");
    for(int i=0;i<3;++i)data(null)[i]/=len;
    O transform=eye(6);
    double skew[]={0.,-off[2],off[1],off[2],0.,-off[0],-off[1],off[0],0.};
    for(int i=0;i<3;++i)for(int j=0;j<3;++j)data(transform)[18+6*i+j]=-skew[3*i+j];
    world=mm(transform,cfg("world"));
    mm(world,null);
    D rot=read(item(pose(q),0),3,3);
    O local=array(6,6);
    std::fill_n(data(local),36,0.);
    for(int i=0;i<3;++i)for(int j=0;j<3;++j)data(local)[6*i+j]=data(local)[21+6*i+j]=rot[3*j+i];
    auto surface=mm(mm(cfg("op"),local),cfg("world"));
    auto H=mm(tr(surface),surface);
    D w=constant("cost",2);
    for(int i=0;i<9;++i)data(H)[i]=w[0]*double(i==0||i==4)+w[1]*data(H)[i];
    auto invbt=invoke("solve",H,tr(b));
    auto dual=mm(b,invbt);
    auto action=mm(invbt,invoke("solve",dual,eye(2)));
    return mm(cfg("world"),action);
}
O Frame::allocate_wrench(O mapping,O action,D off){
    auto w=invoke("einsum",str("ij,kj->ki"),mapping,array(1,2,data(action)));
    return invoke("rebase",w,vec(off,3));
}
O Frame::preview(O context,O w,O& v){
    O z=invoke("preview",w,item(context,0),item(context,1),item(context,2),item(context,3),item(context,4),
               item(context,5),item(context,6),item(context,7),item(context,8));
    D f=read(item(z,3),1,3);
    double n=std::sqrt(f[0]*f[0]+f[1]*f[1]+f[2]*f[2]);
    double gate[]={n,gains[8]-n,double(n<=gains[8]+gains[9])};
    auto u=mm(item(z,13),item(context,9)),tau=array(6);
    D base=read(item(context,10),6);
    for(int i=0;i<6;++i){
        data(u)[i]=base[i]+data(u)[i];data(tau)[i]=std::clamp(data(u)[i],-limits[i],limits[i]);
    }
    v=keep(PyTuple_Pack(4,vec(gate,3),item(context,9),vec(data(u),6),tau));
    return z;
}

void Frame::run(){
    // v1 packet: the adapter has already checked exact lease/plan and map identity.
    check(PyTuple_CheckExact(inputs) && PyTuple_GET_SIZE(inputs)==26,"ABI");
    O header=next();
    check(PyTuple_CheckExact(header) && PyTuple_GET_SIZE(header)==17 && scalar(item(header,0))==2 &&
          scalar(item(header,10))==scalar(cfg("sequence")),"VERSION");
    double t=scalar(item(header,1)),dt=scalar(item(header,2)),since=scalar(item(header,3));
    bool entry=scalar(item(header,4))!=0.;
    double k=scalar(item(header,5)),parent=scalar(item(header,6)),step=scalar(item(header,7));
    check(k>=0 && k<3000 && parent==scalar(item(header,13))+k && step==20*parent &&
          scalar(item(header,8))<=step && step+20<=scalar(item(header,9)) &&
          scalar(item(header,10))==scalar(item(header,14)) && scalar(item(header,14))>0 && scalar(item(header,11))>=0 && scalar(item(header,11))<=2,"PARENT_PHASE");
    D z=get(4),fast=get(2),ref=get(3,2),pt=get(3),hr=get(3,3),hv=get(3),hw=get(3);
    D force=get(3),mom=get(3),q=get(6),dq=get(6),pos=get(3),rot=get(3,3),omega=get(3);
    D target=get(3),target_rot=get(3,3),tau0=get(6);
    Wrench cur{get(3),get(3),get(3)};
    auto samples=next(),hist=next();
    double stamp=scalar(next()),valid=scalar(next()),age=scalar(next());
    check(cursor==26 && PyTuple_CheckExact(samples) && PyTuple_GET_SIZE(samples)==8,"REFERENCE_LAYOUT");
    check(finite_n(ref,6) && finite_n(z,4) && finite_n(hr,9) && finite_n(hv,3) &&
          finite_n(hw,3) && finite_n(fast,2) && finite_n(pt,3),"NONFINITE");
    State x{};
    std::copy_n(z,2,x.q);std::copy_n(z+2,2,x.v);std::copy_n(fast,2,x.a);
    std::copy_n(force,3,x.w);std::copy_n(mom,3,x.w+3);std::copy_n(pt,3,x.pt);
    auto pd=array(2);
    D kp=constant("kp",2),kd=constant("kd",2);
    for(int i=0;i<2;++i)data(pd)[i]=kp[i]*(ref[i]-x.q[i])+kd[i]*(ref[2+i]-x.v[i]);
    int anchor=7;
    while(anchor>=0 && scalar(item(item(samples,anchor),0))>t-.020+1.e-12)--anchor;
    D last=read(item(item(samples,7),1),2),lastv=read(item(item(samples,7),2),2);
    bool held=true;
    for(int i=0;i<2;++i)held&=abs(ref[i]-last[i])<=1.e-12 && abs(ref[2+i]-lastv[i])<=1.e-12;
    bool ok=anchor>=0 && t-.020>=since-1.e-12;
    check(ok||held,"waypoint motion-envelope history is invalid and progress is not held");
    D av=anchor<0?nullptr:read(item(item(samples,anchor),2),2);
    double motion[2]={},margin[2]={};bool exceeded=false;
    for(int i=0;i<2;++i){
        if(ok){
            motion[i]=(ref[i+2]-av[i])/.020; margin[i]=acc[i]-abs(motion[i]);
            check(margin[i]>=-1.e-12,"waypoint scheduled 20 ms motion exceeds registered acceleration limits");
        }
        exceeded|=abs(data(pd)[i])>acc[i]+1.e-12;
    }
    auto action=inverse(x,data(pd));
    // Bumpless inverse-dynamics transfer on the very same measured state.
    // Keep the new mass, predictor, geometry, limits and full filter throughout.
    double age_frames=k-scalar(item(header,15));
    check(age_frames>=0,"TRANSFER_CLOCK");
    if(age_frames<160){
        double z=age_frames/160.;
        double weight=1.-z*z*z*(10.+z*(-15.+6.*z));
        auto reg=invoke("reg",vec(x.q,2),vec(x.v,2),pd);
        auto delta=mm(reg,difference(constant("previous",11),beta,11));
        D offset=read(item(header,16),8);
        check(finite_n(offset,8),"TRANSFER_OFFSET");
        for(int i=0;i<8;++i)carry[i]=weight*offset[i];
        for(int i=0;i<2;++i)data(action)[i]+=weight*data(delta)[i]+carry[6+i];
    }
    check(valid && abs(stamp-t)<=1.e-10,"INCREMENTAL_CLEARANCE_LOST_ALIGNED_CAUSAL_HISTORY");
    check(finite_n(q,6)&&finite_n(dq,6)&&age>=-1.e-9&&age<=T+1.e-9,"ROBOT_ENCODER");
    auto context=robot(q,dq,pos,rot,omega,target,target_rot,hr);
    D off=data(difference(pos,pt,3));
    O b,null,world;
    auto mapping=allocate(z,off,b,null,world);
    O preview0;
    auto w0=allocate_wrench(mapping,action,off);
    auto initial=preview(context,w0,preview0);
    moment(cur,pt);
    O aggregate=weights(hist,stamp,dt,pt);
    D baseline=data(aggregate);
    Wrench old{baseline,baseline+3,pt};
    auto feedback=[&](O cmd){
        Wrench nxt{read(item(cmd,3),1,3),read(item(cmd,12),1,3),pos};
        auto m=moment(nxt,pt);
        auto df=difference(nxt.f,old.f,3),dm=difference(data(m),old.m,3);
        return response(x,data(df),data(dm));
    };
    auto raw=feedback(initial);
    D opt=constant("options",3);
    double bound[]={acc[0]*opt[0],acc[1]*opt[0]},requested[2];
    for(int i=0;i<2;++i)requested[i]=std::clamp(data(raw)[i],-bound[i],bound[i]);
    auto adjusted=clearance(x,requested,bound,hr,hv,hw,k);
    auto correction=mm(mass(z),difference(data(adjusted),data(raw),2));
    bool active=false;
    for(int i=0;i<2;++i){
        data(action)[i]+=data(correction)[i];active|=data(adjusted)[i]!=data(raw)[i];
    }
    save("mass",mass(z));
    check(finite_n(data(action),2),"ACTION");
    // Match tier3.filter_one incl. the shape and summation order of the two residuals.
    auto w=allocate_wrench(mapping,action,off);
    auto ls=invoke("lstsq",world,tr(w),Py_None);
    auto s=tr(item(ls,0));
    auto wr=invoke("einsum",str("ij,kj->ki"),world,s);
    auto trq=invoke("einsum",str("ij,kj->ki"),b,s);
    double wr2=0.,tr2=0.;
    for(int i=0;i<6;++i){double v=data(w)[i]-data(wr)[i];wr2+=v*v;}
    for(int i=0;i<2;++i){double v=data(trq)[i]-data(action)[i];tr2+=v*v;}
    double residual=std::sqrt(tr2);
    O final;
    auto cmd=preview(context,w,final);
    double allocated=norm(data(w),3);
    // An intervention must follow the original path. Never assume a successful TRACK.
    check(std::sqrt(wr2)<=1.e-10 && residual<=1.e-9 && data(item(final,0))[2] &&
          allocated<=scalar(cfg("supervisor"))+1.e-9,"FULL_FILTER_REQUIRED");
    O post=feedback(cmd);
    bool box=true;
    for(int i=0;i<2;++i)box&=abs(data(post)[i])<=bound[i]+1.e-8;
    D cf=read(field(result,"cf"),8);
    double gap=dot(cf+2,data(post),2)+cf[4];
    D tau=read(item(final,3),6),u=read(item(final,2),6);
    bool unsat=true;
    for(int i=0;i<6;++i)unsat&=abs(tau[i]-u[i])<=1.e-10;
    check(scalar(item(header,12))!=0.,"ACTUAL_LOADED_ROBOT_TARGET_GEOMETRY_REJECTED");
    for(int i=0;i<2;++i)check(abs(motion[i])<=acc[i]+1.e-12,"ACTUAL_REFERENCE_20MS_ACCELERATION_LIMIT");
    for(int i=0;i<2;++i){
        double lo=lastv[i],hi=lastv[i];
        if(ok){
            double d=acc[i]*.020;
            lo=av[i]-d;hi=av[i]+d;
            for(int j=7;j>anchor;--j){
                double v=read(item(item(samples,j),2),2)[i];
                check(std::isfinite(v),"nonfinite applied reference history");
                lo=max(lo,v-d);hi=min(hi,v+d);
            }
        }
        check(ref[2+i]>=lo-2.e-14 && ref[2+i]<=hi+2.e-14,"REFERENCE_HOLD_20MS_ACCELERATION_LIMIT");
    }
    check(unsat,"FEEDBACK_OR_GEOMETRY");
    check(t==stamp && abs(dt-T)<1.e-9,"MOTION_ALIGNMENT");
    Wrench nxt{read(item(cmd,3),1,3),read(item(cmd,12),1,3),pos};
    predict(x,old,cur,nxt,tau0,tau,entry,ref);
    save("baseline",aggregate);save("cmd",cmd);save("final",final);
    save("nominal_wrench",w);save("allocation_matrix",b);
    save("pd",pd);save("action",action);save("margin",margin,2);save("motion",motion,2);
    save("anchor",av?vec(av,2):Py_None);save("null",null);save("s",data(s),3);
    save("raw",raw);save("bound",bound,2);save("req",requested,2);save("adjusted",adjusted);
    save("correction",correction);save("post",post);
    double flags[]={double(ok),double(held),double(exceeded),double(active),double(box),gap,double(gap>=cf[5]-1.e-8),
                    residual,allocated,double(unsat)};
    save("flags",flags,10);
    save("identity",header);
}

O compute(O,O const* args,Py_ssize_t n){
    if(n!=2){PyErr_SetString(PyExc_TypeError,"context, packet");return nullptr;}
    auto c=(Context*)PyCapsule_GetPointer(args[0],NAME);
    if(!c)return nullptr;
    try{
        Frame f(*c,args[1]);f.run();Py_INCREF(f.result);return f.result;
    }catch(Failure&){return nullptr;}catch(...){return PyErr_NoMemory();}
}
O echo(O,O packet){Py_INCREF(packet);return packet;}
PyMethodDef methods[]={
    {"create",create,METH_VARARGS,"Bind private numeric model."},
    {"refresh",refresh,METH_VARARGS,"Refresh human constants only."},
    {"compute",reinterpret_cast<PyCFunction>(reinterpret_cast<void(*)(void)>(compute)),METH_FASTCALL,"Evaluate one TASK candidate."},
    {"echo",echo,METH_O,"Measure argument/result boundary."},
    {nullptr,nullptr,0,nullptr}};
PyModuleDef mod={PyModuleDef_HEAD_INIT,"task_core",nullptr,-1,methods,nullptr,nullptr,nullptr,nullptr};
PyMODINIT_FUNC PyInit_task_core(){import_array();return PyModule_Create(&mod);}
