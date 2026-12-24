"""Use directed enclosures to accelerate only conclusive clearance queries."""
import ctypes
import math
import os
from pathlib import Path
import numpy as np


def install():
    import geometry41 as g
    import light_packet as packet
    lib=ctypes.PyDLL(str(Path(__file__).with_name('geometry44.so')))
    prove=lib.prove44
    prove.argtypes=[ctypes.POINTER(ctypes.c_double)]+[ctypes.c_double]*5
    prove.restype=ctypes.c_int
    previous=packet.check_box
    cached={}
    stats=[0,0,0]
    def endpoints(v):
        return [math.nextafter(float(v.a),-math.inf),math.nextafter(float(v.b),math.inf)]
    def constants(env):
        geom=env.geometry
        x,z=geom.plane_x_world,geom.plane_z_world
        _,_,hip=g.constants(x[2],z[2],geom.origin_world_m[2],*geom.hip_plane_m)
        cal=g.STAGE5_GEOMETRY.end_effector_from_cuff
        norm,length,tool=g.tool_geometry(tuple(cal.translation),tuple(cal.rotation.flat))
        if length.a<=0:return None
        cross=g.I(z[0])*g.I(x[1])-g.I(z[1])*g.I(x[0])
        return (ctypes.c_double*29)(
            x[2],z[2],*endpoints(hip),geom.thigh_length_m,env.shank_length_upper_m,
            geom.cuff_distance_m,env.cuff_reference_translation_world_m[2],
            env.registered_proximal_installation_gap_lower_m,g.THIGH_RADIUS_M,g.BED_HEIGHT_M,
            g.SHANK_RADIUS_M,env.existing_shank_margin_m,g.SLEEVE_HALF_LENGTH_M,
            g.STAGE5_GEOMETRY.cuff_bar_length_m,g.SLEEVE_OUTER_RADIUS_M,*endpoints(tool[0]),
            *endpoints(cross),*endpoints(tool[1]),*endpoints(tool[2]),*endpoints(length/norm),
            *endpoints(1/norm),g.STAGE5_GEOMETRY.cuff_bar_radius_m)
    def check(box,env,rom,low,high,floor):
        # Keep alive the exact object whose immutable geometry supplied constants.
        if id(env) not in cached:
            if len(cached)>32:cached.clear()
            cached[id(env)]=(env,constants(env))
        c=cached[id(env)][1]
        lo=np.nextafter(box[:,0]+low-8*np.spacing(np.maximum(1.,abs(box[:,0])+abs(low))),-np.inf)
        hi=np.nextafter(box[:,1]+high+8*np.spacing(np.maximum(1.,abs(box[:,1])+abs(high))),np.inf)
        if not (lo[0]>=rom[0,0] and lo[1]>=rom[1,0] and hi[0]<=rom[0,1] and hi[1]<=rom[1,1]):return False
        v=prove(c,lo[0],hi[0],lo[1],hi[1],floor) if c is not None else 0
        stats[v+1]+=1
        if v:
            if os.getenv('P44_AUDIT_BOX'):
                assert bool(v>0)==previous(box,env,rom,low,high,floor), (box,lo,hi,v)
            return v>0
        return previous(box,env,rom,low,high,floor)
    def native_checker(env,rom):
        c=constants(env)
        bounds=tuple(rom.flat)
        def check_remaining(box,low,high,floor=0.):
            # Same outward padding as check_box, evaluated directly on scalars.
            x,y,u,v=box
            a,b=low
            h,k=high
            l=math.nextafter(x+a-8*math.ulp(max(1.,abs(x)+abs(a))),-math.inf)
            r=math.nextafter(y+h+8*math.ulp(max(1.,abs(y)+abs(h))),math.inf)
            m=math.nextafter(u+b-8*math.ulp(max(1.,abs(u)+abs(b))),-math.inf)
            n=math.nextafter(v+k+8*math.ulp(max(1.,abs(v)+abs(k))),math.inf)
            return (bounds[0]<=l<=r<=bounds[1] and bounds[2]<=m<=n<=bounds[3]
                    and c is not None and prove(c,l,r,m,n,floor)==1)
        return check_remaining
    global for_owner
    for_owner=native_checker
    packet.check_box=check
    return stats
