"""Calculation-only overlays for the frozen controller. No stored actions/acceptance decisions."""
from functools import lru_cache
from fractions import Fraction as F
from math import lcm, comb, cos, sin, sqrt
from collections import Counter
import numpy as np
import inspect,textwrap

@lru_cache(2048)
def _integer_poly(co):
    co=tuple(map(F,co))
    den=lcm(*(v.denominator for v in co))
    return tuple(v.numerator*(den//v.denominator) for v in co),den

def ratval(c,x):
    a,b=_integer_poly(tuple(c))
    n,d=x.numerator,x.denominator
    if n==0:return F(a[0],b) if a else F(0)
    if n==d:return F(sum(a),b)
    v=0;dp=1
    for k in reversed(a):
        v=v*n+k*dp;dp*=d
    return F(v,b*(dp//d)) if a else F(0)

@lru_cache(2048)
def deriv(c,n):
    for _ in range(n):c=tuple(i*v for i,v in enumerate(c) if i)
    return c or (F(0),)

@lru_cache(16384)
def bound(co,lo,hi):
    from interval_certificate import _original_bounds
    if lo==hi:
        v=ratval(co,lo);return v,v
    if lo==0 and hi==1:
        co=[v if isinstance(v,F) else F(v) for v in co]
        while len(co)>1 and co[-1]==0:co.pop()
        n=len(co)-1
        vals=[sum(co[k]*F(comb(j,k),comb(n,k)) for k in range(j+1)) for j in range(n+1)]
        return min(vals),max(vals)
    return _original_bounds(co,lo,hi)

@lru_cache(2048)
def float_polys(co):
    from numpy.polynomial import Polynomial
    p=[Polynomial([float(v) for v in axis]) for axis in co]
    return tuple(tuple(q.deriv(d).coef for q in p) for d in range(3))

def jets(piece,t):
    from numpy.polynomial.polynomial import polyval
    u=t/piece.duration
    return [np.stack([polyval(u,c) for c in co],axis=-1)/piece.duration**d
            for d,co in enumerate(float_polys(piece.coefficients))]

def batch_wrench(model,q,v,a):
    """Mirror the scalar regressor, libm trig and original small BLAS product shapes."""
    from traction_mpc_stage3.human import soft_limit_torque
    from traction_mpc_stage5.architecture_recovery_v2.functional_benchmark import StateResidualHumanModel
    from wrench_proxy import model_wrench
    if type(model) is not StateResidualHumanModel:
        return np.array([model_wrench(model,*x) for x in zip(q,v,a)])
    g=model.geometry
    q1,q2=q.T;v1,v2=v.T;a1,a2=a.T;phi=q1-q2
    def trig(f,x): return np.fromiter(map(f,x),float,len(x))
    c=trig(cos,q2);s=trig(sin,q2);c1=trig(cos,q1);cp=trig(cos,phi)
    r=np.zeros((len(q),2,11))
    r[:,0,0]=a1;r[:,0,1]=-a2;r[:,0,2]=2.*c*a1-c*a2+s*(-2.*v1*v2+v2**2)
    r[:,0,3]=c1;r[:,0,4]=cp;r[:,0,5]=q1;r[:,0,7]=-1.;r[:,0,9]=v1
    r[:,1,1]=-a1+a2;r[:,1,2]=-c*a1+s*v1**2;r[:,1,4]=-cp;r[:,1,6]=q2;r[:,1,8]=-1.;r[:,1,10]=v2
    tau=(r@model.beta)-np.array([soft_limit_torque(x,y,model.rom_human) for x,y in zip(q,v)])
    tau+=model.state_residual_nm(np.concatenate([q,v],axis=1))
    thigh=-trig(sin,q1)[:,None]*g.plane_x_world+c1[:,None]*g.plane_z_world
    shank=-trig(sin,phi)[:,None]*g.plane_x_world+cp[:,None]*g.plane_z_world
    jac=np.stack([g.thigh_length_m*thigh+g.cuff_distance_m*shank,-g.cuff_distance_m*shank],axis=-1)
    ortho=np.array([1.,1.])/sqrt(2.);moment=np.array([1.,-1.])
    projected=jac@ortho
    # Preserve the scalar dot implementation incl. order of each multiply/divide.
    den=np.array([p@p for p in projected])
    if np.any(den<=1e-18):raise RuntimeError('estimated rigid-cuff allocation is singular')
    f=projected*np.array([ortho@t for t in tau])[:,None]/den[:,None]
    my=np.array([moment@(t-j.T@x)/(moment@moment) for t,j,x in zip(tau,jac,f)])
    return np.concatenate([f,-g.joint_axis_world*my[:,None]],axis=1)

def integrands(obj,piece):
    from exact_runtime_reference import ExactPiece
    cache=obj.__dict__.setdefault('_dv4_integrands',{})
    if piece in cache:return cache[piece]
    z=(obj.nodes+1)/2;h=piece.duration
    if isinstance(piece,ExactPiece):
        from quadrature import exact_jets
        xyz=exact_jets(piece,z*h)
    else:xyz=jets(piece,z*h)
    ph=obj.phase
    q,v,a=[m*ph.sign for m in xyz]
    wrench=batch_wrench(obj.proxy.model,ph.start+q,v,a)+obj.proxy.residual
    # Original order matters to SLSQP finite differences.
    value=[(h*w*np.linalg.norm(x[:3]),h*w*np.linalg.norm(x[3:])) for w,x in zip(obj.weights/2,wrench)]
    if len(cache)>=512:cache.clear()
    cache[piece]=value
    return value

def install(arm):
    import exact_runtime_reference as ex,interval_certificate as ic,reference_kernel as rk
    from phase_coordinates import State
    from native_integration import PolynomialSchedule
    import mission_objective as mo,exact_objective as eo
    ic._original_bounds=ic.bounds
    ex.bounds=ic.bounds=lambda c,l,h:bound(tuple(c),l,h)
    ex.eval_poly=ratval
    ex.derivative=lambda c,n:list(deriv(tuple(map(F,c)),n))
    old_state=ex.exact_plan_state
    # Pure function of immutable polynomial pieces, exact durations and the requested time.
    ex.exact_plan_state=lru_cache(4096)(old_state)
    from numpy.polynomial.polynomial import polyval
    def ordinary(self,t):
        if t<0 or t>self.duration:raise ValueError('time outside piece')
        return State(*jets(self,t))
    rk.Piece.sample=ordinary
    # Offset, derivative, sign/start and coefficients determine bounds. Keep results on
    # each unmodified bridge object, with separate copies returned to callers.
    old_bounds=PolynomialSchedule.bounds
    def memo_bounds(self,derivative=0,offset=None):
        cache=self.__dict__.setdefault('_dv4_bounds',{})
        key=(derivative,tuple(self.coordinates.start),tuple(self.coordinates.sign),
             np.asarray([0.,0.] if offset is None else offset,dtype=float).tobytes())
        if key not in cache: cache[key]=old_bounds(self,derivative,offset)
        return tuple(x.copy() for x in cache[key])
    PolynomialSchedule.bounds=memo_bounds
    import exact_cache; exact_cache.install()
    if arm=='cache':return
    # Replace ONLY the quadrature loop in both frozen evaluators. Original analytic
    # integrals and mixed-piece aggregation remain in the source, byte for byte.
    import ast
    for cls in (mo.Objective,eo.Objective):
        old=cls.evaluate
        tree=ast.parse(textwrap.dedent(inspect.getsource(old)))
        class Replace(ast.NodeTransformer):
            hits=0
            def visit_For(self,node):
                if ast.unparse(node.target)=='(z, w)':
                    self.hits+=1
                    body=('JF+=f; JM+=m' if cls is mo.Objective else "totals['JF_pred']+=f; totals['JM_pred']+=m")
                    return ast.parse('for f,m in integrands(self,piece):\n    '+body).body[0]
                return self.generic_visit(node)
            def visit_Call(self,node):
                if ast.unparse(node.func)=='super' and not node.args:
                    return ast.parse('super(_owner,self)',mode='eval').body
                return self.generic_visit(node)
        tr=Replace();tree=tr.visit(tree);assert tr.hits==1
        ns={**old.__globals__,'integrands':integrands,'_owner':cls}
        exec(compile(ast.fix_missing_locations(tree),'<dv4 quadrature>','exec'),ns)
        cls.evaluate=ns['evaluate']
