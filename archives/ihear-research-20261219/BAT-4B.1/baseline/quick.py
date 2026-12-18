"""Private scientific lane with frozen upstream controller and compact native watchdog."""
from live import *
from watch import *
import final6,guard6,boot,pickle
def launch():
    # Fork before the session. No measurements are sent until a current qualifying request.
    rest7.Pipeline.remote=True;rest7.Pipeline.check=False;rest7.channel.solve=rest7.dispatch
    proc=stream8.Fixed(out.name)
    os.sched_setaffinity(0,{int(os.environ['CPU_PAIR'].split(',')[0])})
    return proc
def entry_split():
    # Reuse BAT-3C.14's verified split exactly, with the callable returned directly.
    path=Path('../BAT-3C.14/entry14.py')
    source=path.read_text()
    script=source[source.index('def rebind'):source.index('    return prepare')+len('    return prepare')]
    script=script.replace("Path('data/","(out/'").replace("').write_text(","').write_text(")
    key='return rebind(d5,entry=rebind(entry,stationary=st)),obtain,certify'
    assert key in script
    env=dict(globals(),entry=upper.entry,jet=lab.jet,Bag=Box)
    exec(compile(script.replace(key,'return rebind(entry,stationary=st)'),'<BAT-3C.14 static entry>', 'exec'),env)
    return env['build']()()
def prime(m,ticks,comparison):
    # Only load the frozen code. It still needs the new sample to compute a residual.
    import wrench_proxy
    chk=build_watch()
    proc=launch()
    try:
        initial=entry_split()
        arm=execute_with(lambda *args:None)
        # Bind the real admission callback in the private function globals at handoff.
        mount=backup.code.STAGE5_GEOMETRY.end_effector_from_cuff.translation.copy()
        def stop():return backup.code.RobotStop(mount,min(lab.spec.joint_velocity_completion_tolerance_rad_s))
        return Box(proc=proc,initial=initial,fun=chk,arm=arm,limit=ticks,compare=comparison,m=m,backup=(stop(),stop().robot))
    except BaseException:
        proc.close();raise

class Quick(Scientific):
    def __init__(self,loc,resources):
        self.resources=resources
        self.init_start=now()
        # Precompiled RT function, no instrumentation generated on the live boundary.
        import seam
        def bind(hook):
            resources.arm.__wrapped__.__globals__['check']=hook
            return resources.arm
        with patch.object(seam,'execute_with',bind):
            super().__init__(loc,resources.m)
        self.watch=NativeWatch(self.guard,resources.fun,resources.limit*20+20,resources.compare)
        self.guard.physical=self.watch.check
        if getattr(resources,'native_entry',False):
            self.watch.check()
            require(len(self.guard.native)==1 and self.guard.native[0][0]==self.plant.data.time,'ENTRY_PHYSICAL')
        self.belief=loc['updater'].snapshot()
        self.bindings=None
        if hasattr(resources,'entry_keys'):
            self.origin_model=resources.entry_keys(loc,self.belief)
        else:self.origin_model=lab.model_key(self.belief,loc['clearance'])
        require(self.origin_model==lab.key,'MODEL')
        self.pointers=(self.d['model'],self.d['contract'],self.d['allocator'],self.loc['clearance'])
        self.tail=copy.copy(self.w.applied_commands[-1])
        self.init_end=now()
        self._pre=k=self.w.steps
        self._sample=self.w.samples[-1]
        # Original search by identity is O(number of receipts). The private session
        # appends exactly one pending receipt and never moves or recycles entries.
        self.original_apply=self.w.apply
        fn=self.w.apply.__func__
        assert fn.__name__=='apply'
        self.w.apply=types.MethodType(resources.apply,self.w)
        self.tau0=self.plant.last_joint_torque.copy()
        self.epoch_sample=self.w.samples[-1]['source_capture_ns']
    def eligibility(self,p):
        d=self.d
        b=self.loc['updater'].snapshot()
        # Check live mutable data on every admission. Only the frozen graph uses A5.
        require(revised.version(p)==self.sealed and revised.environment()==revised.ENV and
                d['model_sequence']==351 and all(a is b for a,b in zip(self.pointers,(d['model'],d['contract'],d['allocator'],self.loc['clearance'])))
                and lab.model_key(b,self.loc['clearance'])==lab.key
                and not d.get('stage1g_owner_revoked') and not self.slot.revoked,'VERSION')
    def entry(self,f):
        p=self.resources.initial(f)
        require(np.array_equal(lab.jet(p.x(0))[:2].ravel(),self.loc['reference_state']),'INITIAL_REFERENCE')
        if getattr(self,'first_period',10)!=10:
            p=replace(p,lease=replace(p.lease,end=self.step(self.first_period)))
        self.sealed=revised.version(p)
        return p
    def save(self):
        super().save()
        store('timing_notes.json',dict(init_start=self.init_start,init_end=self.init_end,
                  epoch_sample=self.epoch_sample,watch=self.watch.n,slow=self.watch.slow,exact_checks=self.watch.trial,
                  b_same=self.loc['updater'].snapshot() is self.belief))
        store('origin.json',dict(steps=self._pre,prior=self.tail,sample=self._sample,model=self.belief.sequence,
                    initial=self.tau0,reference=self.loc['reference_state']))
        store('recovery.json',self.d['active_recovery_result'])
        store('limits.json',dict(torque=self.plant.torque_limits_nm,rom=self.guard.rom,robotv=rt.CR12_VELOCITY_LIMITS_RAD_S))
def direct_apply(m):
    src=textwrap.dedent(inspect.getsource(W.apply))
    assert 'if self.steps % self.sensor_steps:' in src
    src=src.replace('if self.steps % self.sensor_steps:', 'if self.steps % self.sensor_steps != m % self.sensor_steps:')
    i=src.index('    old_ctrl =')
    src=src[:i]+"""    if receipt is not self.applied_commands[-1] or receipt['receipt_index']!=len(self.applied_commands)-1 or receipt['applied']:
        raise RuntimeError('NONUNIQUE_RECEIPT')
"""+src[i:]
    i=src.index('next(i for i, row in enumerate(self.applied_commands)')
    j=src.index('if row is receipt)',i)+len('if row is receipt)')
    src=src[:i]+"receipt['receipt_index']"+src[j:]
    ns=dict(W.apply.__globals__,m=m)
    exec(compile(src,'<direct checked index>','exec'),ns)
    (out/'direct.txt').write_text(src)
    return ns['apply']
def process(loc,r,cls):
    a=None
    try:
        stream8.apply_arm(5)
        a=cls(loc,r)
        a.run(r.proc,r.limit)
    except BaseException as ex:
        if a is not None:
            a.reason=str(ex);a.status='FAILED';a.slot.revoke()
            store('fault.json',dict(step=a.w.steps,error=str(ex),state=a.plant.data.time,unknown=a.slot.unknown,
                    trace=traceback.format_exc(),history=a.d.get('last_execution_attempt')))
        raise
    finally:
        speed.end_frame()
        stream8.apply_arm(0)
        if a is not None:
            print('result',a.status,a.reason,a.w.steps,flush=True)
            a.save()
def trial(m,ticks,cls=Quick,compare=False,setup=None):
    r=prime(m,ticks,compare)
    try:
        r.apply=direct_apply(m)
        if setup:setup(r)
        with shifted(m):return start(lambda loc:process(loc,r,cls))
    finally:r.proc.close()
if __name__=='__main__':
    trial(int(sys.argv[1]),int(sys.argv[2]),compare='check' in sys.argv)
