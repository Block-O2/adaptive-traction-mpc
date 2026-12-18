"""Same calibrated envelope, same trigonometry and same native routine.
Two immutable sets of constants in the measurement process only. There are
NO saved margins or q values. Every invocation rechecks the source graph.
"""
from receipted import *
import math,dataclasses
import traction_mpc_stage5.full3d_adaptive_integration_v1.rigid_table_reference as rigid

def install_geometry(r):
    cls=rigid.RigidTableReferenceEnvelopeV1
    f=cls.margins
    source= textwrap.dedent(inspect.getsource(f))
    env=dict(f.__globals__,**inspect.getclosurevars(f).nonlocals)
    assert 'n.table_margins(rows,trigs,params)' in source and env['r'] is rigid
    assert env['n'].table_margins and not hasattr(r,'margins')
    # Get the original block unaltered rather than rebuilding radii from
    # another model. Deliberately bypass older unguarded application caches.
    q=source.index(' g=self.geometry;');fallback=source.index(' if any(np.',q)
    a=source.index('  px=float(');b=source.index('  if not np.all(np.isfinite(params))',a)
    build='def original_constants(self):\n'+source[q:fallback]+textwrap.indent(textwrap.dedent(source[a:b]),' ')+' return params\n'
    evalsrc=source[source.index(' phi=rows[:,0]'):]
    compute='def evaluate(rows,params):\n'+evalsrc
    (out/'rigid_ops.txt').write_text(build+compute)
    exec(compile(build+compute,'<same native margins>','exec'),env)
    energy=env['original_constants'];evaluate=env['evaluate']
    def active():
        return (rigid.STAGE5_GEOMETRY,rigid.STAGE5_GEOMETRY.end_effector_from_cuff,
                rigid.SLEEVE_OUTER_RADIUS_M,rigid.SLEEVE_HALF_LENGTH_M,
                rigid.BED_HEIGHT_M,rigid.SHANK_RADIUS_M,rigid.THIGH_RADIUS_M)
    entries=[]
    debug='oracle' in sys.argv
    r.margins=info=dict(fast=0,old=0,rechecked=0,invalidated=0,refused=[])
    def values(obj):
        # Fingerprint exactly the envelope fields read by original_constants.
        # Both mutable lists and arrays may supply the reference z. Compare
        # bytes even for equal 0/-0. No conversion of an unsupported shape.
        t=obj.cuff_reference_translation_world_m
        if type(t) not in (list,tuple,np.ndarray) or len(t)!=3:return None
        if type(t) is np.ndarray and (t.dtype!=np.float64 or t.shape!=(3,)):return None
        raw=(obj.shank_length_upper_m,t[2],obj.registered_proximal_installation_gap_lower_m,obj.existing_shank_margin_m)
        if not all(type(v) in (float,int,np.float64) for v in raw):return None
        return (type(t),tuple(type(v) for v in raw),np.asarray(raw,'<f8').tobytes())
    def bind(obj):
        if len(entries)==2:return None
        inputs=active()
        try:sealed=pr.seal(obj.geometry,*inputs)
        except (TypeError,AttributeError,AssertionError) as ex:
            info['refused'].append(str(ex)[:100])
            entries.append((obj,None))
            return None
        params=energy(obj)
        require(params.shape==(22,) and np.isfinite(params).all(),'BAD_ORIGINAL_CONSTANTS')
        params=np.frombuffer(params.tobytes(),dtype=np.float64)
        control=values(obj)
        if control is None:entries.append((obj,None));return None
        pair=inputs,sealed,params,obj.geometry,control
        entries.append((obj,pair))
        return pair
    def matches(pair,self):
        old,graph,params,geom,stamp=pair
        a,b,c,d,e,g,h=old
        return (a is rigid.STAGE5_GEOMETRY and b is a.end_effector_from_cuff and
              c is rigid.SLEEVE_OUTER_RADIUS_M and d is rigid.SLEEVE_HALF_LENGTH_M and e is rigid.BED_HEIGHT_M and
              g is rigid.SHANK_RADIUS_M and h is rigid.THIGH_RADIUS_M and self.geometry is geom and
              guard6.same(graph) and values(self)==stamp)
    def margins(self,q):
        if type(self) is cls and type(q) is np.ndarray and q.dtype==np.float64:
            rows=q if q.ndim==2 else q[None,:]
            if rows.ndim==2 and rows.shape[1]==2 and np.isfinite(rows).all():
                if entries and self is entries[0][0]:pair=entries[0][1]
                elif len(entries)>1 and self is entries[1][0]:pair=entries[1][1]
                else:pair=None
                if pair and matches(pair,self):
                    out=evaluate(rows,pair[2])
                    info['fast']+=1
                    if debug:
                        golden=f(self,q)
                        require(out.keys()==golden.keys() and all(out[n].shape==golden[n].shape and
                             out[n].tobytes()==golden[n].tobytes() for n in out),'DYNAMIC_MARGINS')
                        info['rechecked']+=1
                    return out
                if pair:info['invalidated']+=1
        info['old']+=1
        return f(self,q)
    def pair_with(e):
        entries.clear()
        bind(P.envp)
        if e is not P.envp:bind(e)
        info['same_env']=e is P.envp
        info['bound']=len(entries)
    r.pair_with=pair_with
    r.restore_geom=f
    cls.margins=margins

class Proof:
    def preassemble(self,h,b,c):
        super().preassemble(h,b,c)
        self.resources.pair_with(c.envelope)
    def save(self):
        try:super().save()
        finally:
            r=self.resources
            if hasattr(r,'margins'):
                rigid.RigidTableReferenceEnvelopeV1.margins=r.restore_geom
                store('rigid.json',r.margins)
                if 'oracle' in sys.argv:require(r.margins['rechecked']==r.margins['fast'],'AUDIT_GAP')

class RigidFront(Proof,Accepted):pass
def measure_geometry(r):
    share_robot(r)
    install_geometry(r)
if __name__=='__main__':recorded(Certified,RigidFront,measure_geometry)
