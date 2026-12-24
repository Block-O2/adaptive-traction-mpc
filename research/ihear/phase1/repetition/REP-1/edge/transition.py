"""Static preparation and one-shot reuse at the commissioning / recovery boundary.

No wall, worker, actuator or observer access. Cached objects are not commands.
The fit/restore call and all live predicates remain at the observed transition.
"""
from __future__ import annotations
from dataclasses import asdict,replace
from common import Rotation,guard6,now,np,pickle,rt,require
from prepared import seal,compatible

def _roots(*objects):
    try:return seal(*objects)
    except (TypeError,AttributeError,AssertionError):
        # An unknown representation never enables reuse.
        return None

def _point(c):
    def vec(x):
        if type(x) is not np.ndarray or x.dtype!=np.float64 or x.shape!=(2,):return None
        return x.tobytes()
    keys=tuple(map(vec,(c.phase_goal_rad,c.q_waypoint_rad,c.dq_waypoint_rad_s)))
    if None in keys:return None
    return type(c),c.phase,c.execution_context,keys

class Transition:
    def __init__(self,h,control_human,registered,pose):
        self.info=dict(start=now(),rom_hits=0,rom_misses=0,requested=False,reused=False,
                       origin_step=None,reason='NO_SOURCE',comparison=False)
        # Pure initialization of the rotation backend used by the *unchanged*
        # full stationary check. Never used as a terminal pose or observation.
        Rotation.from_matrix(pose.rotation.T @ pose.rotation).as_rotvec()
        self.rom=[(v,_roots(v),asdict(v)) for v in (control_human,registered.rom_human)]
        self.h=h
        self.inputs=h.spec,h.human_model,h.cuff_allocator
        self.guard=_roots(*self.inputs)
        self.packet=None
        self.ask=False
        self.info['finish']=now()

    def export(self,x):
        # The caller still converts BOTH values with rt._jsonable, checks ROM
        # equality and confirms the archived belief at the original boundary.
        for obj,key,tree in self.rom:
            if x is obj and key is not None and guard6.same(key):
                self.info['rom_hits']+=1
                return tree
        self.info['rom_misses']+=1
        return asdict(x)

    def matches(self,h):
        return (h is self.h and h.spec is self.inputs[0] and h.human_model is self.inputs[1]
                and h.cuff_allocator is self.inputs[2] and self.guard is not None
                and guard6.same(self.guard))

    def request(self):
        if not self.info['requested']:
            self.ask=True
            self.info['requested']=True

    def capture(self,h,kw,step):
        self.ask=False
        self.info['origin_step']=step
        c=kw['candidate']
        if not self.matches(h) or kw.get('mapped_override') is not None:
            self.info['reason']='SOURCE_INPUTS'
            return
        key=_point(c)
        if key is None or np.any(c.dq_waypoint_rad_s):
            self.info['reason']='SOURCE_POINT'
            return
        # Same pre-alignment mapping that the current commissioning invocation
        # requires. Leave alignment, feedback, permission and publication alone.
        m=h.prepare(c)
        kw['mapped_override']=m
        # Detach before startup alignment or any execution consumes this object.
        self.packet=(key,pickle.dumps(m,protocol=5))
        self.info['reason']='CAPTURED'

    def old_mapping(self,h,c,*,stationary,prior,oracle):
        packet,self.packet=self.packet,None
        if packet is None or not stationary or not prior or not self.matches(h) or packet[0]!=_point(c):
            self.info['reason']='CHECK_MISS' if packet is not None else self.info['reason']
            return h.prepare(c)
        h._validate_candidate(c)
        # Pure reference mapping depends on spec / prior model / allocator and
        # the validated coordinates. The live candidate, including its new label,
        # is attached here. Neither an old observation nor a command is reused.
        m=replace(pickle.loads(packet[1]),candidate=c)
        if oracle:
            require(compatible(m,h.prepare(c)),'RECOVERY_MAP_DIFFERENCE')
            self.info['comparison']=True
        self.info.update(reused=True,reason='EXACT')
        return m
