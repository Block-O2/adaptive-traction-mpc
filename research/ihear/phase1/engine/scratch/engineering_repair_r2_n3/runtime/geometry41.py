"""Original outward interval expressions with case constants evaluated once."""
from functools import lru_cache
from interval_certificate import I, iv, gap, minimum
from interval_certificate import BED_HEIGHT_M,SHANK_RADIUS_M,THIGH_RADIUS_M,SLEEVE_HALF_LENGTH_M,SLEEVE_OUTER_RADIUS_M,STAGE5_GEOMETRY

@lru_cache(32)
def constants(px,pz,hz,hx,hy):
    hip=I(hz)+I(hx)*I(px)+I(hy)*I(pz)
    return I(px),I(pz),hip

@lru_cache(8)
def tool_geometry(trans,rot):
    t=list(map(I,trans))
    norm=iv.sqrt(sum(x*x for x in t))
    tool=[sum(I(rot[3*k+j])*t[k] for k in range(3)) for j in range(3)]
    return norm,norm-I(SLEEVE_OUTER_RADIUS_M),tool

def geometry(q,env):
    from isolated_worker import check_budget
    check_budget()
    g=env.geometry
    xx,zz=g.plane_x_world,g.plane_z_world
    px,pz,hip=constants(xx[2],zz[2],g.origin_world_m[2],*g.hip_plane_m)
    q1,q2=q
    phi=q1-q2
    cosine,sine=iv.cos(phi),iv.sin(phi)
    thigh=iv.cos(q1)*px+iv.sin(q1)*pz
    shank=cosine*px+sine*pz
    knee=hip+I(g.thigh_length_m)*thigh
    ankle=knee+I(env.shank_length_upper_m)*shank
    cuff=knee+I(g.cuff_distance_m)*shank+I(env.cuff_reference_translation_world_m[2])
    proximal=I(env.registered_proximal_installation_gap_lower_m) if q1.a>=0 and q1.b<=iv.pi.a and abs(float(xx[2]))<1e-9 and float(zz[2])>0 else minimum(hip,knee)-I(THIGH_RADIUS_M)-I(BED_HEIGHT_M)
    sh=I(SLEEVE_HALF_LENGTH_M)*shank
    bar=I(STAGE5_GEOMETRY.cuff_bar_length_m)*shank/2
    out=dict(proximal_thigh_m=proximal,distal_shank_m=minimum(knee,ankle)-I(SHANK_RADIUS_M)-I(BED_HEIGHT_M)-I(env.existing_shank_margin_m),
        sleeve_m=gap(cuff-sh,cuff+sh,shank,SLEEVE_OUTER_RADIUS_M),cuff_bar_m=gap(cuff-bar,cuff+bar,shank,STAGE5_GEOMETRY.cuff_bar_radius_m))
    calibration=STAGE5_GEOMETRY.end_effector_from_cuff
    norm,length,tool=tool_geometry(tuple(calibration.translation),tuple(calibration.rotation.flat))
    if length.a>0:
        cross=I(zz[0])*I(xx[1])-I(zz[1])*I(xx[0])
        ez=shank*tool[0]+cross*tool[1]+(-sine*px+cosine*pz)*tool[2]
        flange=cuff-ez
        out['cuff_adapter_m']=gap(flange,flange+length/norm*ez,ez/norm,.018)
    elif length.b<=0:out['cuff_adapter_m']=cuff-I(.018)-I(BED_HEIGHT_M)
    else:raise ValueError('UNKNOWN_CONNECTOR_BRANCH')
    return out
