"""Estimate support geometry from the prescribed pose and the observed cuff centre.
The mount and the length ratio are not separately identifiable at one posture.
"""
import numpy as np
from dataclasses import replace

def register(geo,start,point):
    origin=geo.origin_world_m
    basis=np.array([geo.plane_x_world,geo.plane_z_world])
    lever=geo.cuff_pose(start).translation-origin
    common=float((point-origin)@lever/(lever@lever))
    offset=point-origin-common*lever
    # The small transverse uncertainty is assigned to fixture registration.
    # A larger discrepancy may be explained by a change in segment ratio.
    # This is a prior on this fixture, never a clearance or safety threshold.
    transverse=basis@offset
    axis=np.cos(start[0])*basis[0]+np.sin(start[0])*basis[1]
    a=geo.thigh_length_m*axis
    A=basis@np.column_stack((a,lever-a))
    cond=np.linalg.cond(A)
    radius=.00025
    portion=max(0.,1.-radius/max(np.linalg.norm(transverse),1e-15))
    scales=np.full(2,common)
    if portion>0 and cond<25.:
        scales+=np.linalg.solve(A,portion*transverse)
    if not np.isfinite(scales).all() or np.any(scales<=0):raise ValueError('SUPPORT_GEOMETRY_DOMAIN')
    mount=basis@(point-origin)-A@scales
    updated=replace(geo,thigh_length_m=geo.thigh_length_m*scales[0],
        knee_to_cuff_in_cuff_m=geo.knee_to_cuff_in_cuff_m*scales[1],hip_plane_m=mount)
    error=basis@(updated.cuff_pose(start).translation-point)
    if np.linalg.norm(error)>1e-9:raise ValueError('SUPPORT_GEOMETRY_CLOSURE')
    return updated,dict(reach=common,offset=offset,scales=scales,cond=cond,mount=mount,closure=error,
                        mount_radius=radius)
