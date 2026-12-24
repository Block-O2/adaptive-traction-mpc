// Scientific only. No persistent pointers. Scalar IEEE-754 operations in numpy order.
#define PY_SSIZE_T_CLEAN
#define NPY_NO_DEPRECATED_API NPY_1_7_API_VERSION
#include <Python.h>
#include <numpy/arrayobject.h>
#include <cmath>
#include <cstdint>
static size_t hits=0,other=0;
static bool ok(PyObject* o,int type,npy_intp n){
    if(!PyArray_CheckExact(o))return false;
    auto a=(PyArrayObject*)o;
    return PyArray_TYPE(a)==type && PyArray_ISCARRAY_RO(a) && PyArray_ISNOTSWAPPED(a)
        && PyArray_NDIM(a)==1 && PyArray_SIZE(a)==n;
}
static double* data(PyObject* o){return (double*)PyArray_DATA((PyArrayObject*)o);}
static PyObject* cross3(PyObject*,PyObject* args){
    PyObject *x,*y;
    if(!PyArg_UnpackTuple(args,"cross3",2,2,&x,&y))return nullptr;
    if(!ok(x,NPY_DOUBLE,3)||!ok(y,NPY_DOUBLE,3)){other++;Py_RETURN_NONE;}
    double* a=data(x);double*b=data(y);
    for(int i=0;i<3;i++) if(!std::isfinite(a[i])||!std::isfinite(b[i])||
        std::abs(a[i])>1e100||std::abs(b[i])>1e100||
        (a[i] && std::abs(a[i])<1e-100)||(b[i] && std::abs(b[i])<1e-100)){
        other++;Py_RETURN_NONE;
    }
    npy_intp n=3;
    PyObject* r=PyArray_SimpleNew(1,&n,NPY_DOUBLE); if(!r)return nullptr;
    double* d=data(r);
    d[0]=a[1]*b[2]-a[2]*b[1];d[1]=a[2]*b[0]-a[0]*b[2];d[2]=a[0]*b[1]-a[1]*b[0];
    hits++;return r;
}
static PyObject* counts(PyObject*,PyObject*){return Py_BuildValue("KK",(unsigned long long)hits,(unsigned long long)other);}
// Inputs are fresh advanced-indexing copies. No cached geometry or ROM.
static PyObject* monitor(PyObject*,PyObject* args){
    if(PyTuple_GET_SIZE(args)!=21) Py_RETURN_NONE;
    auto v=[&](int k){return PyTuple_GET_ITEM(args,k);};
    int sizes[18]={5,5,10,5,6,6,6,2,2,2,6,2,2,2,2,6,12,6};
    for(int i=0;i<18;i++)if(!ok(v(i),i==3?NPY_BOOL:NPY_DOUBLE,sizes[i]))Py_RETURN_NONE;
    double bed=PyFloat_AsDouble(v(18)),time=PyFloat_AsDouble(v(19)),idx=PyFloat_AsDouble(v(20));
    if(PyErr_Occurred())return nullptr;
    npy_intp n=37;
    PyObject* row=PyArray_SimpleNew(1,&n,NPY_DOUBLE); if(!row)return nullptr;
    double*d=data(row);d[0]=time;d[1]=idx;
    auto a=[&](int i){return data(v(i));};
    const auto* cap=(npy_bool*)PyArray_DATA((PyArrayObject*)v(3));
    for(int i=0;i<5;i++){
        double z=a(0)[i],r=1.-z*z;
        double term=cap[i]?1.:std::sqrt(r<0.?0.:r);
        d[2+i]=((a(1)[i]-bed)-a(2)[2*i+1]*std::abs(z))-a(2)[2*i]*term;
    }
    int j=7;
    for(int k=4;k<=10;k++) for(int i=0;i<sizes[k];i++)d[j++]=a(k)[i];
    int code=0;
    for(int i=0;i<37;i++)if(!std::isfinite(d[i]))code=1;
    for(int i=0;!code&&i<5;i++)if(d[2+i]<0)code=2;
    for(int i=0;!code&&i<2;i++)if(d[25+i]<a(11)[i]||d[25+i]>a(12)[i])code=3;
    for(int i=0;!code&&i<2;i++)if(std::abs(d[27+i])>a(13)[i])code=4;
    for(int i=0;!code&&i<2;i++)if(std::abs(d[29+i])>a(14)[i])code=5;
    for(int i=0;!code&&i<6;i++)if(std::abs(d[19+i])>a(15)[i]||
        d[13+i]<a(16)[2*i]||d[13+i]>a(16)[2*i+1])code=6;
    for(int i=0;!code&&i<6;i++)if(std::abs(d[7+i])>a(17)[i])code=7;
    return Py_BuildValue("Ni",row,code);
}
static PyMethodDef methods[]={{"cross3",cross3,METH_VARARGS,nullptr},{"counts",counts,METH_NOARGS,nullptr},
    {"monitor",monitor,METH_VARARGS,nullptr},{nullptr,nullptr,0,nullptr}};
static PyModuleDef mod={PyModuleDef_HEAD_INIT,"local_kernels",nullptr,-1,methods};
PyMODINIT_FUNC PyInit_local_kernels(){import_array();return PyModule_Create(&mod);}
