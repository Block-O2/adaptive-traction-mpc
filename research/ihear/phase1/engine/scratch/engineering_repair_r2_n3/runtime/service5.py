"""Exact two-axis inclusive bounds, immutable grid memoization, host observation."""
from time import monotonic_ns,thread_time_ns

records=[]
def within(lo,hi,left,right):
    return lo[0]<=left[0] and lo[1]<=left[1] and right[0]<=hi[0] and right[1]<=hi[1]

def grid_at(cache,grid,index):
    key=(grid,index)
    if key not in cache:
        if len(cache)>=8:cache.clear()
        cache[key]=grid.at(index)
    return cache[key]

def install(wall):
    original=wall.catch_up
    def measured(*args,**kwargs):
        begin=monotonic_ns()
        cpu=thread_time_ns()
        step=wall.steps
        receipt=wall.active_receipt_index
        try:return original(*args,**kwargs)
        finally:
            used=thread_time_ns()-cpu
            end=monotonic_ns()
            records.append((begin,end,used,step,wall.steps,receipt,str(args[0]) if args else str(kwargs)))
    wall.catch_up=measured
