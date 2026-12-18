"""Late measurements remain on the main path. Proofs come from the original
worker calculation; revalidate identity, continuity and time on the current state.
"""
from both import *
import prefix_jobs,importlib,sys

class Compact(Both):
    worker_selection=True
    prechecked=True
    def adapt(self,src,g):
        src=super().adapt(src,g)
        src=once(src,'continuity = stationary_emitted_boundary(','continuity = tail_check(')
        g['tail_check']=self.tail_check
        r=(out/'recovery_code.txt').read_text()
        i=r.index('    if terminal_selection_enabled:')
        j=r.index('    reference_dq = zeros.copy()',i)
        r=r[:i]+'''    if not (terminal_selection_enabled and options.get("recovery_terminal_center") and coordinate_handoff):
        raise ValueError("NOT_NOMINAL_RECOVERY")
'''+r[j:]
        r=once(r,'            (attempts,selected),planning_ms=pending["job"].collect(locals())','''            outputs,planning_ms=pending["job"].collect(locals())
            if pending["job"].token.get("select_terminal"):
                attempts,selected,selection=outputs
                if not selection["feasible"]:raise ValueError("RECOVERY_TARGET")
                recovery_reference_target = np.asarray(selection["reference_target_rad"]).copy()
                result["terminal_reference_selection"]=selection
            else:
                attempts,selected=outputs
            client.current_proof=pending["job"].token["geometry"]''')
        (out/'recovery_code.txt').write_text(r)
        (out/'commission_code.txt').write_text(src)
        exec(compile('from __future__ import annotations\n'+r,'<terminal on same worker>','exec'),g)
        return src
    def tail_check(self,trace,emitted,duration):
        # Native sensor times are strictly increasing at 5 ms. Require coverage
        # before using the suffix; use the entire original function otherwise.
        k=int(math.ceil(duration/.005))+3
        ok=len(trace)>k and trace[-k]['time_s']<trace[-1]['time_s']-duration-1.e-10
        result=rt.stationary_emitted_boundary(trace[-k:] if ok else trace,emitted,duration)
        if self.check:
            require(result==rt.stationary_emitted_boundary(trace,emitted,duration),'STATIONARY_WINDOW')
        return result
    def activate(self,**kw):
        require('certificate_geometry_at_request' not in kw,'PROOF_CONTEXT')
        require(self.current_proof==key(kw['clearance']),'GEOMETRY_CHANGE')
        # Validation's optional geometry input is already present in the original
        # API. Reuse only when the worker returned the exact unaltered schedule.
        s=kw['schedule']
        require(self.atom and self.atom[0]==source_key(kw['belief'],s.candidate,s,S()),'PROOF_CHANGED')
        v=super().activate(certificate_geometry_at_request=self.current_proof,**kw)
        g=v['original_geometry_certificate_reused']
        self.reuses[-1].update(geometry_reused=g,lower=v['current_geometry_continuous_lower_m'])
        if self.check:
            o=V(**kw)
            for k in ('feasible','reference_continuity','current_geometry_continuous_lower_m','current_model_mechanics'):
                require(rt._jsonable(v[k])==rt._jsonable(o[k]),'PROOF_DIFFERENCE_'+k)
            self.reuses[-1]['recomputed_same']=True
        return v
    @contextmanager
    def install(self):
        with super().install():
            raw=rt._execute_interval
            def safe_call(d,**kw):
                # The observer and candidate are immutable for this lower step.
                # Avoid reading plant time in the activation closure while the
                # physical lane owns the plant. Phase time is checked again at e.
                v=d.get('activation_validator')
                if v is None or not d.get('plan_to_activate'):return raw(d,**kw)
                req=d['plan_to_activate']
                check=v()
                d['activation_validator']=lambda:check
                try:
                    require(check['feasible'] and d['plan_to_activate'] is req,'PRECHECK_FAILED')
                    return raw(d,**kw)
                finally:
                    if d.get('activation_validator'):d['activation_validator']=v
            with patch.object(rt,'_execute_interval',safe_call):yield
def compact(cls=Joined,pre=Compact,fn=None,hook=None):
    term=importlib.import_module(rt.__package__+'.terminal_reference')
    prefix_jobs.terminal=term.select_robust_terminal_reference
    return shared(cls,pre,fn,hook)
if __name__=='__main__':
    Compact.check='check' in sys.argv
    compact()
