"""Reuse repeated scalar clearance queries for one OFF sensor sample only."""
import numpy as np

def install(loc):
    if loc['qualification_arm']!='commissioning_only':
        raise ValueError('OFF-only measured-query reuse')
    clearance=loc['clearance']
    import native_geometry
    native_geometry.owner_geometry_cache={'env':clearance.envelope}
    cls=type(clearance)
    original=cls.evaluate
    wall=loc['runtime']['wall_session']
    cached={}
    def evaluate(self,q):
        if self is not clearance or not isinstance(q,np.ndarray) or q.shape!=(2,) or q.dtype!=np.float64:
            return original(self,q)
        stamp=wall.sampled_estimates[-1]['sample_time_s']
        key=(stamp,q.tobytes())
        if key in cached:return cached[key]
        value=original(self,q)
        if len(cached)>8:cached.clear()
        cached[key]=value
        return value
    cls.evaluate=evaluate
