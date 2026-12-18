// Only fixed sized, finite binary64 arguments. None asks for the frozen implementation.
#define PY_SSIZE_T_CLEAN
#define NPY_NO_DEPRECATED_API NPY_1_7_API_VERSION
#include <Python.h>
#include <numpy/arrayobject.h>
#include <cmath>
#include <initializer_list>
#include <cstring>
#include <cstdint>
#include <ctime>
static unsigned long long hit[6]={},ns[6]={};
static bool meter=false;
static uint64_t cpu(){timespec z; clock_gettime(CLOCK_THREAD_CPUTIME_ID,&z);return uint64_t(z.tv_sec)*1000000000+z.tv_nsec;}
struct Watch{int i; uint64_t a; Watch(int k):i(k),a(meter?cpu():0){} ~Watch(){if(meter)ns[i]+=cpu()-a;}};
static PyObject* counts(PyObject*,PyObject* b){
  PyObject* r=PyList_New(0);
  if(!r)return nullptr;
  for(int i=0;i<6;i++){auto v=Py_BuildValue("(KK)",hit[i],ns[i]); if(!v||PyList_Append(r,v)<0){Py_XDECREF(v);Py_DECREF(r);return nullptr;} Py_DECREF(v);hit[i]=ns[i]=0;}
  meter=b==Py_True;return r;
}
static double *check(PyObject *x,int m,int n=0){
  if(!PyArray_CheckExact(x))return nullptr;
  auto a=(PyArrayObject*)x;
  if(PyArray_TYPE(a)!=NPY_DOUBLE||!PyArray_ISCARRAY_RO(a)||!PyArray_ISNOTSWAPPED(a)
     ||PyArray_NDIM(a)!=(n?2:1)||PyArray_DIM(a,0)!=m||(n&&PyArray_DIM(a,1)!=n))return nullptr;
  auto p=(double*)PyArray_DATA(a);
  for(int i=0;i<m*(n?n:1);i++)if(!std::isfinite(p[i])||std::abs(p[i])>1.e80)return nullptr;
  return p;
}
static PyObject *arr(int n,int m=0){
  npy_intp dims[2]={n,m};return PyArray_SimpleNew(m?2:1,dims,NPY_DOUBLE);
}
static double *ptr(PyObject* x){return (double*)PyArray_DATA((PyArrayObject*)x);}
static PyObject *vec(PyObject*,PyObject* args){
  Watch t(0);PyObject *x;int n;
  if(!PyArg_ParseTuple(args,"Oi",&x,&n))return nullptr;
  if(n<=0||n>32||!check(x,n))Py_RETURN_NONE;
  ++hit[0];return PyArray_NewCopy((PyArrayObject*)x,NPY_CORDER);
}
static PyObject *near(PyObject*,PyObject* args){
  Watch t(1);PyObject *x,*y;
  if(!PyArg_ParseTuple(args,"OO",&x,&y))return nullptr;
  for(int n:{2,3,9}){
    auto a=check(x,n==9?3:n,n==9?3:0);auto b=check(y,n==9?3:n,n==9?3:0);
    if(a&&b){++hit[1];for(int i=0;i<n;i++)if(std::abs(a[i]-b[i])>1.e-12)Py_RETURN_FALSE;Py_RETURN_TRUE;}
  }Py_RETURN_NONE;
}
static PyObject *pose(PyObject*,PyObject *args){
  Watch t(2);PyObject *q0,*hip0,*o0,*x0,*z0,*y0;double L,D,delta;
  if(!PyArg_ParseTuple(args,"OOOOOOddd",&q0,&hip0,&o0,&x0,&z0,&y0,&L,&D,&delta))return nullptr;
  auto q=check(q0,2),h=check(hip0,2),o=check(o0,3),x=check(x0,3),z=check(z0,3),y=check(y0,3);
  if(!q||!h||!o||!x||!z||!y||!(L>0&&L<5&&D>0&&D<5&&std::isfinite(delta)))Py_RETURN_NONE;
  auto r=arr(3,3),p=arr(3);
  if(!r||!p){Py_XDECREF(r);Py_XDECREF(p);return nullptr;}
  double phi=q[0]-q[1],a=phi-delta,c=std::cos(a),s=std::sin(a);
  double u=(h[0]+L*std::cos(q[0]))+D*std::cos(phi);
  double v=(h[1]+L*std::sin(q[0]))+D*std::sin(phi);
  for(int i=0;i<3;i++){
    ptr(p)[i]=(o[i]+u*x[i])+v*z[i];
    ptr(r)[3*i]=c*x[i]+s*z[i];ptr(r)[3*i+1]=y[i];ptr(r)[3*i+2]=-s*x[i]+c*z[i];
  }
  ++hit[2];return Py_BuildValue("NN",r,p);
}
static PyObject *preview(PyObject*,PyObject *args){
  Watch t(3); if(PyTuple_GET_SIZE(args)!=10)Py_RETURN_NONE;
  double* a[10];for(int i=0;i<10;i++){
    auto v=PyTuple_GET_ITEM(args,i);a[i]=i?check(v,3):check(v,1,6);if(!a[i])Py_RETURN_NONE;
  }
  // Allocate disjoint copies. Reusing a writable view across different fields would change the ABI.
  auto out=PyTuple_New(14); if(!out)return nullptr;
  for(int i=0;i<14;i++){
    auto v=arr(1,i==13?6:3);
    if(!v){Py_DECREF(out);return nullptr;} PyTuple_SET_ITEM(out,i,v);
  }
  auto d=[&](int j){return ptr(PyTuple_GET_ITEM(out,j));};
  for(int i=0;i<3;i++){
    d(0)[i]=a[1][i];d(1)[i]=a[2][i];d(2)[i]=a[0][i];
    d(3)[i]=d(13)[i]=(a[1][i]+a[2][i])+a[0][i];
    for(int j=4;j<11;j++)d(j)[i]=a[j-1][i];
    d(11)[i]=a[0][3+i];d(12)[i]=d(13)[3+i]=(a[8][i]+a[9][i])+a[0][3+i];
  }
  ++hit[3];return out;
}
static PyObject* rebase(PyObject*,PyObject *args){
  Watch t(4);PyObject *f,*p;
  if(!PyArg_ParseTuple(args,"OO",&f,&p))return nullptr;
  auto w=check(f,1,6),r=check(p,3);if(!w||!r)Py_RETURN_NONE;
  auto b=arr(1,6);if(!b)return nullptr;auto z=ptr(b);
  for(int i=0;i<3;i++){
    int j=(i+1)%3,k=(i+2)%3;
    z[i]=w[i];z[3+i]=w[3+i]-(r[j]*w[k]-r[k]*w[j]);
  }
  ++hit[4];return b;
}
static PyObject* burst(PyObject*,PyObject *args){
  Watch t(5);PyObject *a,*b,*c,*e;double h;
  if(!PyArg_ParseTuple(args,"OOOOd",&a,&b,&c,&e,&h))return nullptr;
  auto q=check(a,2),v=check(b,2),acc=check(c,2),end=check(e,2);
  if(!q||!v||!acc||!end||h!=0.005)Py_RETURN_NONE;
  auto res=arr(4,2);if(!res)return nullptr;auto out=ptr(res);
  for(int j=0;j<2;j++){out[j]=q[j];out[6+j]=end[j];}
  for(int i=0;i<2;i++){
    double turn=acc[i]!=0?-v[i]/acc[i]:0.;
    turn=turn<0.?0.:(turn>h?h:turn);
    for(int j=0;j<2;j++)out[2+i*2+j]=q[j]+(v[j]+(.5*turn)*acc[j])*turn;
  }
  ++hit[5];return res;
}
static PyMethodDef ops[]={{"vec",vec,METH_VARARGS,nullptr},{"near",near,METH_VARARGS,nullptr},
 {"pose",pose,METH_VARARGS,nullptr},{"preview",preview,METH_VARARGS,nullptr},
 {"rebase",rebase,METH_VARARGS,nullptr},{"poses",burst,METH_VARARGS,nullptr},
 {"counts",counts,METH_O,nullptr},{nullptr,nullptr,0,nullptr}};
static PyModuleDef mod={PyModuleDef_HEAD_INIT,"bat6",nullptr,-1,ops};
PyMODINIT_FUNC PyInit_bat6(){import_array();return PyModule_Create(&mod);}
