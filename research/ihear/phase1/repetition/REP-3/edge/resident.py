"""Startup only. Read one byte per page of our loaded executable segment."""
from pathlib import Path
import ctypes
import os
import resource
import time
import task_core

def prepare():
    t0=time.monotonic_ns()
    c0=time.thread_time_ns()
    old=resource.getrusage(resource.RUSAGE_THREAD)
    so=Path(task_core.__file__).resolve(strict=True)
    expected=Path(__file__).resolve().parents[1]/'work'
    if so.parent!=expected or not so.name.startswith('task_core.'):
        raise RuntimeError('TASK_MODULE_ORIGIN')
    stat=so.stat()
    pagesize=os.sysconf('SC_PAGESIZE')
    touched=0
    # The extension is held by this module, is not unloadable during startup
    # and has no writable code segments. Check device, inode, access and bounds.
    for row in Path('/proc/self/maps').read_text().splitlines():
        fields=row.split(None,5)
        if len(fields)!=6 or fields[5]!=str(so) or fields[1]!='r-xp':continue
        region,_,offset,dev,ino,_=fields
        start,end=[int(v,16) for v in region.split('-')]
        major,minor=[int(v,16) for v in dev.split(':')]
        if (int(ino)!=stat.st_ino or os.makedev(major,minor)!=stat.st_dev or
            start%pagesize or end%pagesize or start>=end or
            int(offset,16)+end-start-pagesize>=stat.st_size):
            raise RuntimeError('TASK_TEXT_LAYOUT')
        for addr in range(start,end,pagesize):
            ctypes.c_ubyte.from_address(addr).value
            touched+=1
    if not touched:raise RuntimeError('TASK_TEXT_MISSING')
    end=resource.getrusage(resource.RUSAGE_THREAD)
    return dict(start=t0,finish=time.monotonic_ns(),cpu=time.thread_time_ns()-c0,pages=touched,
                page_size=pagesize,major=end.ru_majflt-old.ru_majflt,minor=end.ru_minflt-old.ru_minflt)
