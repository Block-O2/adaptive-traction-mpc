"""Use the same sequenced-packet link for startup work. The child computes
references. It owns neither a live plant nor a permit. The parent applies all
observation-dependent vetoes. Code fragments are taken from the installed,
frozen controller at run time. Stored in each run for source inspection.
"""
from cold import *
import select
import integrated
from contextlib import contextmanager

def extract(src,start,end):
    i=src.index(start)
    return textwrap.dedent(src[i:src.index(end,i)])

def function(name,keys,body,scope):
    code='from __future__ import annotations\ndef '+name+'('+keys+'):\n'+textwrap.indent(body.strip()+'\n','    ')
    g=dict(scope)
    exec(compile(code,'<'+name+'>','exec'),g)
    (out/(name+'.txt')).write_text(code)
    return g[name]

C_KEYS='spec envelope commissioning_waypoints prescribed_commissioning_waypoints segment segment_duration recovery_options observation'
R_KEYS='spec scheduler clearance belief target_model reference_q reference_dq reference_ddq now_s start_time_s timeout_s minimum_duration_s phase model_activated coordinate_handoff recovery_reference_target target_observation target_interface old_robot_cuff_pose measurement'
SHOW_KEYS='spec new_contract reference_q reference_dq reference_ddq target_observation target_interface measurement target_model runtime plant bridge label'
def pick(names,scope):
    return {name:scope[name] for name in names.split()}

def describe(p):
    def vec(x):return (x.shape,x.dtype.str,x.tobytes())
    return seal((vec(p.attachment_from_cuff.translation),vec(p.attachment_from_cuff.rotation),vec(p.neutral_robot_q),
                 p.translational_velocity_feedback_source,vec(p.torque_limits_nm),type(p._measured_robot_model).__name__,
                 type(p._control_velocity_robot_model).__name__))

def install_formulas():
    global commission,restore,preflight,worker_plant
    c,r=(inspect.getsource(f) for f in (rt._run_executed_case,rt._run_dev_a_active_recovery))
    worker_plant=lab.sensor_plant()
    k=extract(c,'            commissioning_terminal_selection = None','            planning_ms = ')
    commission=function('commission',C_KEYS.replace(' ',',')+',runtime',k+'return selection,commissioning_terminal_selection',vars(rt))
    k=extract(r,'            attempts: list[dict[str, Any]]','            planning_ms = ')
    restore=function('recovery',R_KEYS.replace(' ',',')+',runtime,plant,count',
        """result={'segments':range(count)}
zeros=np.zeros(2)
new_contract=HumanWaypointMPCShadowContractV1(spec,target_model,runtime['allocator'])
mechanics_screen=AdaptiveMechanicsScreenV22()
"""+k+'return attempts,selected',vars(rt))
    k=extract(r,'                            origin_candidate = _candidate','                    attempt["feasible"] = True')
    preflight=function('preflight',SHOW_KEYS.replace(' ',','),
        "attempt={}\n"+k+"return initial_preview",vars(rt))

def solve_prefix(z,plant):
    t=z['token'];u=z['prefix']
    if t['stage']=='COMMISSIONING':
        require(t['source']==u['observation'].sample_timestamp_s and t['type']==u['segment'],'COMMISSION_SOURCE')
        return commission(**u)
    plant.neutral_robot_q=z['neutral'].copy()
    require(t['stage']=='ACTIVE_RECOVERY' and t['source']==u['target_observation'].sample_timestamp_s
          and t['source']==u['measurement'].sample_time_s and t['type']==u['phase']
          and t['belief']==u['belief'].sequence==351,('RECOVERY_SOURCE',t,u['target_observation'].sample_timestamp_s,u['measurement'].sample_time_s))
    require(t['geometry']==key(u['clearance']),'RECOVERY_GEOMETRY')
    require(t['robot']==describe(plant).hex(),('RECOVERY_ROBOT',t['robot'],describe(plant).hex()))
    if t.get('select_terminal'):
        # Consume only the initial fitted observation and its exact reference
        # origin. The clearance object is the request copy. No future sensing.
        require(u['count']==0 and u['phase']=='CAPTURE' and not u['model_activated'],'TERMINAL_SOURCE')
        sel=terminal(spec=u['spec'],goal=np.asarray(u['spec'].start_return_target_rad),clearance=u['clearance'],origin=u['reference_q'])
        require(sel['feasible'],'ACTIVE_RECOVERY_TERMINAL_REFERENCE_SEARCH_NO_FEASIBLE_POINT_FOUND')
        u['recovery_reference_target']=np.asarray(sel['reference_target_rad']).copy()
        return (*restore(plant=plant,**u),sel)
    return restore(plant=plant,**u)

def dispatch(b,z):
    if 'prefix' not in z:return planned(b,z)
    ref=Q.sample
    def fast(s,t):return exactjet(s,t,ref)
    with patch.object(Q,'sample',fast):
        ans=solve_prefix(z,worker_plant)
    return dict(result=ans)

class PrefixJob:
    def __init__(self,holder,stage,context,delay):
        p=holder.proc;self.owner=holder
        require(p.pending is None and delay>=1 and delay<19,'PREFIX_PENDING')
        self.life=l=context['lifecycle']
        self.d=context['runtime'];self.delay=delay
        t=context['observation'].sample_timestamp_s
        self.req=q=l.request(stage,t,asynchronous=True)
        self.v=l.source_versions[q.request_id]
        self.w=self.d['wall_session'];self.i=self.w.steps
        require(self.w.source_ns(t)==q.sensor_capture_ns and self.i%20==0,'PREFIX_TIMESTAMP')
        self.token=token=dict(prefix=True,stage=stage,idx=q.request_id,source=t,capture=q.sensor_capture_ns,
                              epoch=self.w.epoch_ns,step=self.i,delay=delay)
        if stage=='COMMISSIONING':
            k=pick(C_KEYS,context)
            k['runtime']={'model':Box(geometry=self.d['model'].geometry)}
            token.update(type=k['segment'])
            self.origin=seal((k['commissioning_waypoints'],k['envelope'],k['runtime']['model'].geometry))
        else:
            k=pick(R_KEYS,context)
            k['runtime']={'allocator':self.d['allocator']}
            k['count']=len(context['result']['segments'])
            token.update(type=k['phase'],geometry=key(k['clearance']),robot=describe(context['plant']).hex(),
                         belief=k['belief'].sequence)
            self.origin=original(context)
            if getattr(holder,'worker_selection',False) and k['count']==0:
                token.update(select_terminal=True)
        frame=dict(token=token,prefix=k)
        if stage=='ACTIVE_RECOVERY':
            frame['neutral']=context['plant'].neutral_robot_q
        self.sent=now();p.pending=self
        l.mark(q,'enqueue_ns',self.sent)
        self.sha,self.size=p.link.submit(frame)
        self.done=now()
        self.hold=holder.check
        if self.hold:self.raw=pickle.dumps(frame,5)
    def collect(self,d):
        link=self.owner.proc.link;l=self.life;q=self.req;t=self.token
        require(self.w.steps-self.i==20*self.delay and self.w.epoch_ns==t['epoch'] and self.w.active
              and self.owner.proc.pending is self and self.w is d['runtime']['wall_session']
              and l.version_provider().episode_epoch==self.v.episode_epoch and l._outstanding is q
              and not self.w.limit_violations and not self.d.get('stage1g_owner_revoked'),'PREFIX_JOB_CONTEXT')
        if t['stage']=='COMMISSIONING':
            require(t['type']==d['segment'] and self.origin==seal((d['commissioning_waypoints'],d['envelope'],
                    self.d['model'].geometry)),'COMMISSION_CHANGED')
        else:
            require(t['type']==d['phase'] and self.origin==original(d) and key(d['clearance'])==t['geometry']
                    and describe(d['plant']).hex()==t['robot'],'RECOVERY_CHANGED')
        moment=now()
        a=link.try_recv()
        if a is None:
            if self.owner.pace:self.owner.reject('PREFIX_WORKER_LATE')
            if not select.select([link.sock],[],[],3)[0]:raise RuntimeError('PREFIX_NO_REPLY')
            a=link.try_recv()
        require(a is not None and a['token']==t and a['pid']==link.pid and a['input_sha']==self.sha,'PREFIX_RECEIPT')
        if 'error' in a:raise RuntimeError(a['stack'])
        ws=a['start'][0];we=a['finish'][0]
        require(q.sensor_capture_ns<=self.sent<=ws<=we<=a['collected']<=a['decoded'],'PREFIX_IPC_CLOCK')
        l.mark(q,'worker_start_ns',ws);l.mark(q,'compute_finish_ns',we)
        l.receipt_versions[q.request_id]=l.version_provider()
        l.mark_once(q,'scientific_receipt_ns')
        require(not l.expired(q),'PREFIX_AGE')
        self.owner.proc.pending=None
        rec=dict(**t,pid=link.pid,source_step=self.i,current_step=self.w.steps,
            enqueued=self.sent,sent=self.done,request_bytes=self.size,response_bytes=a['size'],
            ws=ws,we=we,first_poll=moment,received=a['collected'],decoded=a['decoded'],input_sha=self.sha,output_sha=a['output_sha'])
        self.owner.jobs.append(rec)
        if self.hold:
            o=solve_prefix(pickle.loads(self.raw),self.owner.oracle)
            require(pr.compatible(o,a['result']),'PREFIX_DIFFERENCE')
            rec['equivalent']=True
        return a['result'],(we-ws)*1e-6
def original(d):
    return seal((d['reference_q'],d['reference_dq'],d['reference_ddq'],d['belief'],d['runtime']['allocator'],
                 d['spec'],d['old_robot_cuff_pose'],d['model_activated'],d['recovery_reference_target']))
