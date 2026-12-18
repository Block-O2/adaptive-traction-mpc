// Fail to the original function on every change. Snapshot tuples own references.
// Only supports a whitelist of ordinary, native-endian C double vectors/matrices.
#define PY_SSIZE_T_CLEAN
#define NPY_NO_DEPRECATED_API NPY_1_7_API_VERSION
#include <Python.h>
#include <numpy/arrayobject.h>
#include <cstring>
static bool matches(PyObject* graph) {
    if(!PyTuple_CheckExact(graph))return false;
    for(Py_ssize_t i=0;i<PyTuple_GET_SIZE(graph);++i){
        PyObject* row=PyTuple_GET_ITEM(graph,i);
        if(!PyTuple_CheckExact(row))return false;
        const auto len=PyTuple_GET_SIZE(row);
        if(len==3){
            auto obj=PyTuple_GET_ITEM(row,0),klass=PyTuple_GET_ITEM(row,1),pairs=PyTuple_GET_ITEM(row,2);
            if((PyObject*)Py_TYPE(obj)!=klass||!PyTuple_CheckExact(pairs))return false;
            auto d=PyObject_GetAttrString(obj,"__dict__");
            if(!d)return false;
            bool ok=PyDict_CheckExact(d)&&PyTuple_GET_SIZE(pairs)==2*PyDict_Size(d);
            Py_ssize_t pos=0,j=0;PyObject *k,*v;
            while(ok&&PyDict_Next(d,&pos,&k,&v)){
                ok=PyTuple_GET_ITEM(pairs,j)==k&&PyTuple_GET_ITEM(pairs,j+1)==v;
                j+=2;
            }
            Py_DECREF(d);
            if(!ok)return false;
        }else if(len==5){
            auto obj=PyTuple_GET_ITEM(row,0),dt=PyTuple_GET_ITEM(row,1),dims=PyTuple_GET_ITEM(row,2);
            auto flags=PyTuple_GET_ITEM(row,3),content=PyTuple_GET_ITEM(row,4);
            if(!PyArray_CheckExact(obj)||!PyTuple_CheckExact(dims)||!PyBytes_CheckExact(content)||!PyLong_CheckExact(flags))return false;
            auto a=(PyArrayObject*)obj;
            int n=PyArray_NDIM(a);
            if(PyTuple_GET_SIZE(dims)!=n||PyArray_TYPE(a)!=NPY_DOUBLE||!PyArray_ISNOTSWAPPED(a)
                ||!PyArray_ISCARRAY_RO(a)||(PyObject*)PyArray_DESCR(a)!=dt||PyArray_FLAGS(a)!=PyLong_AsLong(flags))return false;
            for(int j=0;j<n;j++){
                auto z=PyTuple_GET_ITEM(dims,j);
                if(!PyLong_CheckExact(z)||PyArray_DIM(a,j)!=PyLong_AsLong(z))return false;
            }
            if(PyBytes_GET_SIZE(content)!=PyArray_NBYTES(a)||std::memcmp(PyArray_DATA(a),PyBytes_AS_STRING(content),PyBytes_GET_SIZE(content)))return false;
        }else return false;
    }
    return true;
}
static PyObject* same(PyObject*, PyObject* g){
    bool equal=matches(g);
    if(PyErr_Occurred())return nullptr;
    return PyBool_FromLong(equal);
}
static PyMethodDef ops[]={{"same",same,METH_O,nullptr},{nullptr,nullptr,0,nullptr}};
static PyModuleDef mod={PyModuleDef_HEAD_INIT,"guard6",nullptr,-1,ops};
PyMODINIT_FUNC PyInit_guard6(){import_array();return PyModule_Create(&mod);}
