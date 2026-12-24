"""Profile an unchanged Scientific version provider. Optionally resolve the unique episode path once."""
import inspect,types
from collections import Counter
from time import perf_counter_ns
from profiling import meter,wrapped,data
import json
from pathlib import Path
from threading import current_thread
def cell(x):
    def load():return x
    return load.__closure__[0]
class EpochPath:
    def __init__(self,p):self.resolved=p.resolve()
    def resolve(self):return self.resolved
def install(loc,folder,cache):
    import light_policy
    runtime=loc['runtime'];life=runtime['plan_lifecycle']
    if not runtime['wall_session'].scientific:return
    source=life.version_provider
    assert inspect.getsource(source).count('output_dir')==1 and 'str(output_dir.resolve())' in inspect.getsource(source)
    cells=list(source.__closure__);i=source.__code__.co_freevars.index('output_dir')
    path=cells[i].cell_contents;resolved=EpochPath(path);cells[i]=cell(resolved)
    fast=types.FunctionType(source.__code__,source.__globals__,source.__name__,source.__defaults__,tuple(cells))
    assert fast()==source()
    life.version_provider=wrapped(fast if cache else source,'scientific_version')
    for obj,name,bucket in [(loc['updater'],'snapshot','belief_snapshot'),(runtime['clearance'] if 'clearance' in runtime else loc['clearance'],'evaluate','runtime_clearance')]:
        # Snapshot on mutable updater would bind the source instance when deepcopy runs. Only use on OFF.
        if name=='snapshot' and loc['qualification_arm']!='commissioning_only':continue
        if name=='snapshot':
            klass=type(obj);setattr(klass,name,wrapped(getattr(klass,name),bucket))
    cert=light_policy.certify
    failures=Counter();spent=Counter()
    def tracked(*args,**kwargs):
        thread=current_thread().name
        lengths={k:len(v) for k,v in data.items() if k[0]==thread}
        try:return cert(*args,**kwargs)
        except (ValueError,RuntimeError,ArithmeticError) as error:
            failures[str(error)]+=1
            for k,v in data.items():
                if k[0]==thread:spent[k[1]]+=sum(v[lengths.get(k,0):])
            raise
    light_policy.certify=tracked
    def close():
        assert path.resolve()==resolved.resolved
        (folder/'retry_attribution.json').write_text(json.dumps(dict(failures=failures,exclusive_ms=spent,cache=cache,episode=str(resolved.resolved)),indent=1))
    return close
