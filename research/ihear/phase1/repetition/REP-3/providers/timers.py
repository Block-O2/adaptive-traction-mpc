from base import *
import resource,csv
fd=os.open('/proc/thread-self/schedstat',os.O_RDONLY)
def mark():
    wall=clock();cpu=time.thread_time_ns()
    q=int(os.pread(fd,128,0).split()[1])
    h=resource.getrusage(resource.RUSAGE_THREAD)
    return wall,cpu,q,h.ru_nvcsw,h.ru_nivcsw,h.ru_minflt
def span(a,b):
    return dict(zip(['wall','cpu','wait','vol','invol','faults'],(y-x for x,y in zip(a,b))))
def put(file,rows):
    with Path(file).open('w',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
