"""Offline constants only. Nominal registration is not a sensor.
Keep the dynamic commissioning, short history proof, ROM veto, belief handoff,
live bridge and all actual feedback. No prior physical sample is read here.
"""
from tail_guard import *
class DeferJSON:
    """Only the unchanged JSON evidence, no execution data is constructed here."""
    def dumps(self,data,**kw):
        require(self.saved is None and kw==dict(indent=2) and data['identifier']=='OFF'
                and not data['fit_performed'] and data['sequence']==351,'OFF_EVIDENCE')
        self.saved=(data.copy(),kw)
        return 'queued'
    def flush(self,paper):
        if self.saved is not None:
            data,kw=self.saved
            assert paper.pending==['queued']
            paper.pending[0]=json.dumps(data,**kw)
    def __init__(self):self.saved=None

class ConstantsOnly:
    def prepare_cold(self):
        super().prepare_cold()
        self.assembly={}
        self.json_off=DeferJSON()
        self.tail_savings=[]
        save=self.paper.save
        def commit():
            self.json_off.flush(self.paper)
            save()
        self.paper.save=commit
    def adapt(self,src,g):
        src=super().adapt(src,g)
        restore=g['_fit_and_replay_commissioning']
        m=inspect.getclosurevars(restore).nonlocals
        self.asset_belief=m['belief']
        require(self.asset_belief.sequence==351 and m['evidence'] is self.paper,'NO_LIVE_FIT')
        g['_fit_and_replay_commissioning']=types.FunctionType(restore.__code__,dict(restore.__globals__,json=self.json_off),
                    restore.__name__,restore.__defaults__,restore.__closure__)
        src=once(src,'        lifecycle = _start_scientific_session_epoch(','        client.offline_pose(runtime,spec)\n        lifecycle = _start_scientific_session_epoch(')
        r=(out/'recovery_code.txt').read_text()
        r=once(r,'new_start_pose = new_contract.prepare(prior_support).reference.world_from_cuff',
                     'new_start_pose = client.pose_for(new_contract,prior_support,belief)')
        (out/'commission_code.txt').write_text(src)
        (out/'recovery_code.txt').write_text(r)
        exec(compile('from __future__ import annotations\n'+r,'<frozen registered pose>','exec'),g)
        return src
    def offline_pose(self,d,spec):
        t=now()
        require(not d.get('wall_session'),'AFTER_EPOCH')
        a=self.asset_belief
        h=rt.HumanWaypointMPCShadowContractV1(spec,a.human_model(),d['allocator'])
        c=rt._candidate("recovery_prior_support",rt.TaskPhase.RETURN,
                   np.asarray(spec.start_return_target_rad,dtype=float),np.zeros(2),spec,
                   rt.WaypointExecutionContext.ACTIVE_RECOVERY)
        self.shape_contract=h
        self.pose=h.prepare(c).reference.world_from_cuff
        self.pose_key=seal((a,spec,h.cuff_allocator,c,self.pose))
        self.assembly.update(start=t,ready=now(),signature=self.pose_key.hex())
    def pose_for(self,h,c,a):
        require(a is self.asset_belief and h.cuff_allocator is self.shape_contract.cuff_allocator and
             h.spec is self.shape_contract.spec and self.assembly['ready']<=self.E,'WRONG_OFFLINE_ASSET')
        same=self.pose_key==seal((a,h.spec,h.cuff_allocator,c,self.pose))
        self.assembly.update(reused=same,epoch=self.E,current=now(),compared=self.crosscheck)
        if not same:return h.prepare(c).reference.world_from_cuff
        if self.crosscheck:require(compatible(self.pose,h.prepare(c).reference.world_from_cuff),'START_POSE')
        return self.pose
    def tail_check(self,trace,emitted,duration):
        # The stationary test is a maximum of four per-row terms. If the
        # emitted rows match exactly, evaluate that term once for each of the
        # two required endpoints. Still verify every trace q,dq,ddq.
        def token(r):
            p=r['pose']
            a=p.translation,p.rotation,r['twist']
            if any(type(x) is not np.ndarray or x.dtype!=np.float64 for x in a):return None
            return r['mode'],tuple((x.shape,x.tobytes()) for x in a)
        z=token(emitted[-1]) if emitted else None
        if len(emitted)<=2 or not z or any(token(v)!=z for v in emitted[:-1]):
            self.tail_savings.append(False)
            return super().tail_check(trace,emitted,duration)
        self.tail_savings.append(True)
        result=super().tail_check(trace,emitted[-2:],duration)
        result['emitted_pose_samples']=len(emitted)
        if self.crosscheck:require(result==rt.stationary_emitted_boundary(trace,emitted,duration),'STATIONARY_DIFF')
        return result
    def save(self):
        super().save()
        store('offline_pose.json',dict(**self.assembly,uniform_history=self.tail_savings))
class AssetFront(ConstantsOnly,PacketFront):pass
if __name__=='__main__':
    with parent_wake(),packet_scope():slack_run(SameTask,AssetFront,share_robot)
