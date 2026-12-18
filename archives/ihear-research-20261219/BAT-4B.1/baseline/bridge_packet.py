"""The CURRENT activation preview still runs in the caller. Only the bridge
pose at t=0 and the endpoint checks, both previously evaluated by the planner,
travel in its one reply. No prior loaded or measured proof is returned.
"""
from once_robot import *
import prefix_jobs as pj

def proof_input(d):
    # Include every parameter used to map a static reference. A live observer
    # and measured interface are purposely not inputs to this static object.
    return seal((d['reference_q'],d['reference_dq'],d['reference_ddq'],d['belief'],
            d['runtime']['allocator'],d['spec'],d['old_robot_cuff_pose'],d['target_model'],
            d['model_activated'],d['recovery_reference_target']))

base_formulas=install_formulas
def formulas():
    base_formulas()
    r=(out/'recovery.txt').read_text()
    r=once(r,'selected = (planned_candidate, schedule, screen, bridge)',"""selected = (planned_candidate, schedule, screen, bridge,
                        ((origin_mapped,bridge.endpoint_jumps()) if bridge is not None and coordinate_handoff else None))""")
    (out/'bridge_reply.txt').write_text(r)
    g=dict(pj.restore.__globals__)
    exec(compile(r,'<reply with static bridge>','exec'),g)
    pj.restore=g['recovery']
    p=(out/'preflight.txt').read_text()
    p=once(p,'def preflight(','def measured(origin_mapped,')
    p=p[:p.index('    origin_candidate =')]+p[p.index('    preview_context ='):]
    (out/'current_preview.txt').write_text(p)
    g=dict(pj.preflight.__globals__)
    exec(compile(p,'<measured preview>','exec'),g)
    pj.measured=g['measured']

class Packet:
    def adapt(self,src,g):
        src=super().adapt(src,g)
        self.initial_maps=[]
        s=(out/'recovery_code.txt').read_text()
        s=once(s,'        truth, measurement = _capture_boundary(runtime)','        first_map = None\n        truth, measurement = _capture_boundary(runtime)')
        s=once(s,'planned_candidate, schedule, screen, bridge = selected','planned_candidate, schedule, screen, bridge, packet = selected')
        s=once(s,'                preview_value=preflight(**pick(SHOW_KEYS,locals()))','''                if packet is None or not coordinate_handoff:raise ValueError("ACTIVATION_PACKET")
                first_map, endpoint_check = packet
                preview_value=client.preview_packet(first_map, endpoint_check, **pick(SHOW_KEYS,locals()))''')
        assert s.count('pending["bridge"].endpoint_jumps()')==2
        s=s.replace('pending["bridge"].endpoint_jumps()','endpoint_check')
        s=once(s,'            mapped = contract.prepare(candidate)\n            if active_segment is not None and active_segment["bridge"] is not None:', '''            if first_map is not None:
                mapped=client.promotion(first_map, contract, candidate, active_segment, elapsed,
                                        reference_q, reference_dq, reference_ddq, new_contract)
            else:
                mapped = contract.prepare(candidate)
            if first_map is None and active_segment is not None and active_segment["bridge"] is not None:''')
        (out/'recovery_code.txt').write_text(s)
        (out/'bridge_map.txt').write_text(inspect.getsource(g['mapped_with_bridge']))
        exec(compile('from __future__ import annotations\n'+s,'<static bridge reply>','exec'),g)
        return src
    def preview_packet(self,mapped,end,**kw):
        c=mapped.candidate
        require(kw['target_observation'].sample_timestamp_s==kw['measurement'].sample_time_s==kw['plant'].data.time
            and c.label==kw['label']+'_activation_preview' and compatible(c.q_waypoint_rad,kw['reference_q'])
            and compatible(c.dq_waypoint_rad_s,kw['reference_dq']),'BRIDGE_KEY')
        val=pj.measured(mapped,**kw)
        if self.crosscheck:
            require(compatible(kw['bridge'].endpoint_jumps(),end) and compatible(pj.preflight(**kw),val),'ACTIVATION_PREVIEW_DIFF')
        self.initial_maps.append(dict(s=self.w.steps,sample_time_s=kw['measurement'].sample_time_s,
            label=kw['label'],compared=self.crosscheck,**val))
        return val
    def promotion(self,mapped,h,c,segment,t,q,v,a,other):
        require(t==0 and segment['bridge'] is not None and h.human_model is other.human_model
            and h.cuff_allocator is other.cuff_allocator and h.spec is other.spec and self.w.steps==self.initial_maps[-1]['s'],
            'ACTIVATION_BINDING')
        h._validate_candidate(c)
        x=mapped.candidate
        require(compatible(replace(x,label=c.label),c) and compatible(q,c.q_waypoint_rad)
          and compatible(v,c.dq_waypoint_rad_s) and not np.any(a),'ACTIVATION_REFERENCE')
        m=replace(mapped,candidate=c)
        if self.crosscheck:
            base=rt._run_dev_a_active_recovery.__globals__['mapped_with_bridge'](h.prepare(c),c,q,v,a,segment['bridge'],t)
            require(compatible(base,m),'BRIDGE_PROMOTION')
        return m
    def save(self):
        super().save()
        if hasattr(self,'initial_maps'):store('bridge_activation.json',self.initial_maps)

class PacketFront(Packet,SameFront):pass
@contextmanager
def packet_scope():
    import both
    with patch.object(both,'install_formulas',formulas),patch.object(pj,'original',proof_input):yield

if __name__=='__main__':
    with packet_scope():slack_run(SameTask,PacketFront,share_robot)
