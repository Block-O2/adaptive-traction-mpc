"""Async calibration+recovery on the sole pre-existing BAT channel.
Every wait is an ordinary fresh-feedback interval, fully logged and charged.
"""
from prefix_jobs import *
class Both(Cold):
    leads=(4,8)
    def prepare_cold(self):
        super().prepare_cold()
        self.jobs=[];self.previews=[]
        self.oracle=lab.sensor_plant() if self.check else None
    def adapt(self,src,g):
        src=super().adapt(src,g)
        src=once(src,'    commissioning_pending_wait_steps = 0\n','    cold_job = None\n    commissioning_pending_wait_steps = 0\n')
        i=src.index('            timing_request = (None if lifecycle')
        j=src.index('            event = {"timing_request_id"',i)
        stop=src.index('        if dev_d_rigid_table_reference and commissioning_pending_wait_steps > 0:',j)
        # Wait on the original stationary-endpoint path. The request exists only
        # once; the current measured clearance veto is above this block on each tick.
        header="""            if cold_job is None:
                cold_job = PrefixJob(client,'COMMISSIONING',locals(),client.leads[0])
                commissioning_pending_wait_steps = cold_job.delay
                commissioning_duration += cold_job.delay*CONTROL_DT_S
                commissioning_steps += cold_job.delay
            elif commissioning_pending_wait_steps == 0:
                timing_request=cold_job.req
                (selection,commissioning_terminal_selection),planning_ms=cold_job.collect(locals())
"""
        events=src[j:stop].replace('"request_time_s": float(truth.time_s)','"request_time_s": timing_request.source_sample_time_s').replace(
            '"measurement_time_s": float(observation.sample_timestamp_s)','"measurement_time_s": timing_request.source_sample_time_s')
        events=once(events,'event["replayed_pending_physical_steps"] = commissioning_pending_wait_steps',
            'event["real_pending_control_intervals"] = cold_job.delay\n            cold_job = None')
        src=src[:i]+header+textwrap.indent(events,'    ')+src[stop:]
        r=inspect.getsource(rt._run_dev_a_active_recovery)
        i=r.index('            timing_request = (None if lifecycle')
        j=r.index('            if selected is None:',i)
        stop=r.index('        if pending is not None and pending["remaining_wait_steps"] == 0:',j)
        events=r[j:stop]
        a=events.index('            delay_steps = ')
        c=events.index('            pending = {',a)
        events=events[:a]+"""            plan_age_s = now_s - timing_request.source_sample_time_s
            delay_steps = 0
            client.atom=(source_key(belief,planned_candidate,schedule,mechanics_screen),pack(screen))
            if bridge is not None:
                target_observation,target_interface=observer.update(
                    measurement,target_model,human_model_version=f"belief_{belief.sequence}")
                label=planned_candidate.label
                preview_value=preflight(**pick(SHOW_KEYS,locals()))
                client.previews.append(dict(source_s=timing_request.source_sample_time_s,now=now_s,**preview_value))
"""+events[c:]
        events=events.replace('"request_time_s": now_s','"request_time_s": timing_request.source_sample_time_s').replace(
             '"request_measurement_time_s": observation.sample_timestamp_s','"request_measurement_time_s": timing_request.source_sample_time_s')
        events=once(events,'"label": label','"label": planned_candidate.label')
        header="""            prefix_job=PrefixJob(client,'ACTIVE_RECOVERY',locals(),client.leads[1])
            pending=dict(job=prefix_job,remaining_wait_steps=prefix_job.delay)
        if pending is not None and pending["remaining_wait_steps"]==0 and 'job' in pending:
            timing_request=pending["job"].req
            (attempts,selected),planning_ms=pending["job"].collect(locals())
"""
        r=r[:i]+header+events+r[stop:]
        # Trace the reference actually fed to the low-level contract. Its old
        # human coordinates differ from fitted coordinates before the bridge.
        r=once(r,'"q_ref_rad": reference_q.copy(), "dq_ref_rad_s": reference_dq.copy(),',
             '"q_ref_rad": candidate.q_waypoint_rad.copy(), "dq_ref_rad_s": reference_dq.copy(),')
        import prefix_jobs
        g.update(client=self,PrefixJob=PrefixJob,pick=pick,preflight=prefix_jobs.preflight,
            SHOW_KEYS=SHOW_KEYS,source_key=source_key,pack=lambda s:pickle.dumps(s,protocol=5))
        (out/'commission_code.txt').write_text(src)
        (out/'recovery_code.txt').write_text(r)
        exec(compile('from __future__ import annotations\n'+r,'<async recovery>','exec'),g)
        return src
    def save(self):
        super().save()
        table('prefix_jobs.csv',self.jobs)
        store('previews.json',self.previews)
    def apply(self,w,c,write,commit,r,kw):
        # Equivalent phase-reserve test using actual integration position.
        d=w.runtime
        if d.get('plan_to_activate') and d.get('activation_validator'):
            v=d['activation_validation']
            require(v['feasible'] and w.plant.data.time+v['schedule_duration_s']<=v['phase_deadline_physics_s']+1e-12,
                  'ACTUAL_REMAINING_PHASE_TIME')
        return super().apply(w,c,write,commit,r,kw)

def shared(cls=Joined,front=Both,fn=None,hook=None):
    install_formulas()
    def setup(r):
        nonlocal resources
        resources=r
        if fn:fn(r)
    def attach(p):
        p.proc=resources.proc
        if hook:hook(p)
    resources=None
    with patch.object(integrated,'planned',dispatch):
        joint(cls,front,setup,attach)
if __name__=='__main__':
    mode=sys.argv[6] if len(sys.argv)>6 else ''
    if mode=='check':Both.check=True
    shared()
