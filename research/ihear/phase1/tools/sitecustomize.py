"""Record distinct Python opens and extension loads. Landlock also covers native IO."""
import os,sys
def install():
    root=os.environ['IHEAR_ROOT']
    dest=os.open(os.environ['IHEAR_AUDIT'],os.O_WRONLY|os.O_APPEND|os.O_CREAT,0o600)
    seen=set()
    def record(event,args):
        if event=='open' or event=='ctypes.dlopen':name=args[0]
        elif event=='import':name=args[1]
        elif event=='subprocess.Popen':name=args[0]
        else:return
        if not isinstance(name,(bytes,str)):return
        role=event
        if event=='open' and isinstance(name,str) and (name.endswith(('.py','.json','.txt','.csv','.xml','.cpp','.md','.sh','.so','.npz')) or name.endswith('SHA256SUMS')):
            f=sys._getframe().f_back
            while f and not f.f_code.co_filename.startswith(root+'/'):f=f.f_back
            if f:
                func=f.f_code.co_name
                role='checksum' if func in ('digest','sha','sha256','hash_file') else 'open'
        key=(role,name)
        if key in seen:return
        seen.add(key)
        s=os.path.abspath(os.fsdecode(name))
        if s.startswith(root+'/'):s='package/'+s[len(root)+1:]
        elif s.startswith(('/proc/','/dev/','/sys/','/usr/','/etc/','/lib/')):return
        elif '/lib/python' in s:s='environment/'+s.split('/lib/python',1)[1]
        os.write(dest,(role+'\t'+s+'\n').encode())
    sys.addaudithook(record)
    os.write(dest,b'audit\tactive\n')
if 'IHEAR_AUDIT' in os.environ:install()
