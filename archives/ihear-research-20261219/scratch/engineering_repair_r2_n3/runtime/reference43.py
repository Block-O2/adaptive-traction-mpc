"""B TASK reference provider. All plant operations remain in the B runtime."""
import hashlib
import copy
import math
import os
import pickle
import time
from types import SimpleNamespace

import numpy as np
from phase_coordinates import Phase, Limits
from native_integration import model_key
from r1_motion import measured_residual
from baseline import rt
from light_packet import DT, H, certify, schedule, jerk_piece
import isolated_worker as worker
from grid43 import Grid

clock = time.monotonic_ns
LEASE = .030
events = []
gc_pauses = []
gc_callback = None
gc_initial = None
jobs = []
snapshots = []
# MPC_10 measured maxima: 3.77 ms IPC and 5.07 ms pickup; retain 6 ms for commit.
DELIVERY_RESERVE_NS = 16_000_000
names = ('q_rad', 'dq_rad_s', 'ddq_rad_s2')

def jet(x):
    return np.concatenate([getattr(x, field) for field in names])

def scripted(policy_kwargs, index):
    k = policy_kwargs
    # Ramp up for one interval, release acceleration on the second, then coast.
    amplitude = (1., -1.)[index] if index < 2 else 0.
    jerk = amplitude * np.array([2., 3.]) * k['phase'].sign
    candidate = rt._candidate('D1', k['task_phase'], k['phase'].goal, np.zeros(2), k['scheduler'].spec)
    segment = schedule([jerk_piece(k['x'], jerk)], candidate)
    from light_packet import Denied
    for radius in (.006,.003,.0008):
        try:
            p = certify(segment, k['scheduler'], k['belief'], k['limits'], k['offset'], radius, k['phase'].sign, k['source'])
            return p, dict(mode='D1', selected=jerk.tolist(),radius=radius)
        except Denied as err:
            if str(err)!='offset_geometry_or_ROM' or radius==.0008:
                raise

def solve(mode, index, blob, original, deadline, inject):
    k = {}
    begin = clock()
    worker.deadline_ns = deadline
    try:
        if inject:
            time.sleep(.065)
        k = pickle.loads(blob)
        k.pop('discard_prior', False)  # R1 has no mutable decision history to replay.
        worker.check_budget()
        raw = k.pop('belief_bytes')
        if hashlib.sha256(raw).hexdigest() != original[1]:
            raise ValueError('belief transport')
        k['belief'] = pickle.loads(raw)
        key = model_key(k['belief'], k['scheduler'].clearance_evaluator)
        if (key[0], key[2]) != (original[0], original[2]):
            raise ValueError('geometry transport')
        if k['residual'] is None:
            from wrench_proxy import model_wrench
            q,v,a=k['observed']
            k['residual']=k['wrench']-model_wrench(k['belief'].human_model(),q,v,a)
        p, row = scripted(k, index) if mode == 'D1' else worker.policy(**k)
        if p.key != key:
            raise ValueError('worker packet identity')
        p.key = original
        # Avoid serializing cached sample jets for nine unused entry nodes.
        stop = p.stops[-1]
        from light_packet import qbox
        boxes=np.array([qbox(piece) for s in (p.normal,stop) for piece in s.plan.pieces])
        p.stop_path_box=np.column_stack((boxes[:,:,0].min(axis=0),boxes[:,:,1].max(axis=0)))
        p.path_pieces=list(zip((*p.normal.plan.pieces,*stop.plan.pieces),boxes))
        if os.getenv('P44_OWNER'):
            from fractions import Fraction
            p.remaining_boxes=[]
            elapsed=0.
            for piece,box in p.path_pieces:
                cells=[(elapsed+piece.duration*(j+1)/8,tuple(map(float,qbox(piece,Fraction(j,8),Fraction(j+1,8)).flat))) for j in range(8)]
                elapsed+=piece.duration
                p.remaining_boxes.append((elapsed,tuple(map(float,box.flat)),cells))
        end = stop.sample(stop.duration_s)
        if np.max(np.abs(jet(end)[2:])) > 1e-10:
            raise ValueError('nonstationary brake endpoint')
        p.stops = (stop,)
        p.normal_grid, p.brake_grid = Grid(p.normal), Grid(stop)
        p.preview_bands=[]
        if mode=='MPC' and deadline-clock()>4_000_000:
            try:preview_bands(p,k)
            except TimeoutError:pass
        for grid,s in ((p.normal_grid,p.normal),(p.brake_grid,stop)):
            for i in (0,grid.count//2,grid.count):
                if max(abs(jet(grid.at(i))-jet(s.sample(min(s.duration_s,i*.00025)))))>1e-10:
                    raise ValueError('native grid sampler mismatch')
        # Cached exact sample jets are private scratch. The transmitted
        # lattice maps and polynomial coefficients retain their identities.
        for path in (p.normal,stop):
            path.__dict__.pop('_jet_cache',None)
        payload = pickle.dumps((p, row), protocol=5)
        worker.check_budget()
        finished=clock()
        if os.getenv('P44_FAULT')=='late_packet' and index==int(os.getenv('P44_FAULT_INDEX','1')):
            # Transport fault after the complete certificate and its budget
            # check. The executing owner continues independently.
            time.sleep(.150)
        return payload, None, begin, finished
    except Exception as err:
        detail = worker.policy.record[-1] if mode == 'MPC' and worker.policy.record else {}
        if detail.get('failure') and detail.get('epoch') == k.get('epoch_s'):
            return None, repr(err) + ' ' + str(detail), begin, clock()
        return None, repr(err), begin, clock()
    finally:
        worker.deadline_ns = None

def preview_bands(p,k):
    """Offer extra geometry evidence; every FAST use checks the observed offset."""
    from light_packet import check_box
    sch=k['scheduler']
    env=sch.clearance_evaluator.envelope
    rom=np.asarray(sch.spec.q_bounds_rad).copy()
    rom[:,0]=np.maximum(rom[:,0],k['limits'].rom[:,0])
    rom[:,1]=np.minimum(rom[:,1],k['limits'].rom[:,1])
    q,v,a=k['observed']
    offsets=[k['offset']]
    for j in (0,p.normal_grid.count//2,p.normal_grid.count):
        dt=k['epoch_s']-k['source']+j*.00025
        offsets.append(q+v*dt+.5*a*dt*dt-p.normal_grid.at(j).q_rad)
    # The forecast selects which boxes to try. The outward interval test,
    # original ROM and actual measured-state reserve decide their validity.
    for centers in (offsets,offsets[1:],offsets[-2:]):
        worker.check_budget()
        low=np.nextafter(np.min(centers,axis=0)-.002,-np.inf)
        high=np.nextafter(np.max(centers,axis=0)+.002,np.inf)
        if all(check_box(box,env,rom,low,high,0.) for _,box in p.path_pieces):
            p.preview_bands.append((low,high))
            break

def prewarm():
    os.sched_setaffinity(0, {4})
    return worker.ready()

def prepare(mode):
    import dense_probe, profiling
    from exact_cache import install
    from original_exact_sampler import install as sampler
    install()
    sampler()
    os.environ['P42_WARM'] = '1'
    worker.start()
    worker.service.submit(prewarm).result()
    global lane
    lane = mode

class Provider:
    def __init__(self, loc):
        if os.getenv('P44_GC'):
            import gc
            global gc_callback,gc_initial
            gc_initial=gc.isenabled()
            if os.getenv('P44_GC')=='defer':
                gc.disable()
            else:
                starts={}
                def record_gc(phase,info):
                    generation=info['generation']
                    if phase=='start':starts[generation]=clock()
                    elif generation in starts:gc_pauses.append((generation,starts.pop(generation),clock()))
                gc_callback=record_gc
                gc.callbacks.append(record_gc)
        if os.getenv('P44_OFF_CACHE'):
            import owner44
            owner44.install(loc)
        from time_adapter import NewTaskClock
        self.r = loc['runtime']
        if loc['qualification_arm'] != 'commissioning_only':
            raise ValueError('R1 requires frozen commissioning belief')
        old_clock = self.r['sensor_task_clock']
        self.r['sensor_task_clock'] = NewTaskClock(projected_dwell=old_clock.projected_dwell)
        self.w = self.r['wall_session']
        self.life = self.r['plan_lifecycle']
        self.sch = loc['scheduler']
        spec = self.sch.spec
        self.spec = spec
        self.b = loc['updater'].snapshot()
        m = self.b.human_model()
        self.model=m
        from owner_cache42 import install
        self.observe_current=install(self.r,m)
        self.key = model_key(self.b, self.sch.clearance_evaluator)
        self.raw = pickle.dumps(self.b, protocol=5)
        self.V = np.asarray(spec.task_joint_velocity_limit_rad_s)
        self.A = np.asarray(spec.task_joint_acceleration_limit_rad_s2)
        self.lim = Limits(self.V*self.sch.reference_velocity_fraction, self.A*self.sch.reference_acceleration_fraction, np.c_[m.q_min_rad,m.q_max_rad])
        self.rom = np.stack((np.maximum(self.lim.rom[:,0],np.asarray(spec.q_bounds_rad)[:,0]),
                             np.minimum(self.lim.rom[:,1],np.asarray(spec.q_bounds_rad)[:,1])),axis=1)
        if os.getenv('P44_OWNER'):
            from geometry_fast44 import for_owner
            self.quick_box=for_owner(self.sch.clearance_evaluator.envelope,self.rom)
        self.rest = SimpleNamespace(q_rad=loc['reference_state'][:2].copy(), dq_rad_s=loc['reference_state'][2:].copy(), ddq_rad_s2=loc['reference_acceleration'].copy())
        old = self.w.applied_commands[self.w.active_receipt_index]
        if not (old.get('applied') and old.get('supervisor_mode')=='TRACK' and
                np.allclose(old['q_ref_rad'],self.rest.q_rad,rtol=0,atol=1e-10) and
                np.max(abs(jet(self.rest)[2:]))<=1e-10 and np.max(abs(old['dq_ref_rad_s']))<=1e-10):
            raise ValueError('previous B loaded receipt inconsistent')
        self.task_start = loc['task_start_time']
        self.nodes = []
        self.backup = None
        self.retry_from_release=False
        self.future = self.req = None
        self.phase = None
        self.braking = self.terminal = False
        self.hold_since = None
        self.n = 0
        self.limit = math.inf
        self.recheck_step = math.inf
        self.guards = ()
        self.proved_boxes=[]
        self.box_cache={}
        self.current_id = None
        self.last_stop_receipt = None
        self.endpoint_receipt = None
        self.rest_packet = None
        self.closed_stop_receipt = None
        self.stop_cursor = 0
        # Refuse a simulation interval before crossing any command's coverage.
        # Such a run is a host failure, even when no positive old step crossed.
        self.fast_native = bool(os.getenv("P5_ENGINE"))
        self.recent_grid = {}
        prev = self.w._step
        def guard():
            if self.w.steps >= self.limit:
                if events[-1]['event']!='lease_failure':
                    events.append(dict(event='lease_failure', last=self.w.active_receipt_index, limit=self.limit, step=self.w.steps, host=clock(), physics=self.w.plant.data.time))
                raise RuntimeError('P43_NATIVE_COMMAND_COVERAGE_EXHAUSTED')
            if self.w.steps >= self.recheck_step:
                self.check_sensor_tube()
        if self.fast_native:
            self.w.p5_guard = guard
            self.w.p5_next_check = min(self.limit,self.recheck_step)
        else:
            def checked_step():
                if self.w.steps >= self.limit:
                    if events[-1]['event']!='lease_failure':
                        events.append(dict(event='lease_failure', last=self.w.active_receipt_index, limit=self.limit, step=self.w.steps, host=clock(), physics=self.w.plant.data.time))
                    raise RuntimeError('P43_NATIVE_COMMAND_COVERAGE_EXHAUSTED')
                if self.w.steps >= self.recheck_step:
                    self.check_sensor_tube()
                return prev()
            self.w._step = checked_step
        self.label = SimpleNamespace(candidate=SimpleNamespace(label='P43_loaded'))
        self.phase_at_entry = loc['task_state'].phase
        self.after_activation = None
        activate=self.life.activate
        def activate_then_offer(request,write,**kw):
            result=activate(request,write,**kw)
            inputs=self.after_activation
            self.after_activation=None
            if inputs is not None and inputs[0] is request and self.req is None and not self.terminal and not self.braking:
                self.offer_next(inputs[1],float(self.w.plant.data.time))
            return result
        self.life.activate=activate_then_offer
        events.append(dict(event='handoff', time=self.task_start, jet=jet(self.rest).tolist(), receipt=old['receipt_index']))

    def check_sensor_tube(self):
        self.recheck_step=self.sensor_tube(self.guards,self.limit)
        if self.fast_native:self.w.p5_next_check=min(self.limit,self.recheck_step)
        self.w.applied_commands[self.w.active_receipt_index]['p43_sensor_checks']+=1

    def sensor_tube(self,guards,limit):
        sample=self.w.sampled_estimates[-1]
        ts=sample['sample_time_s']
        k=round((ts-self.w.origin_physics_s)/self.w.dt)
        if not 0<=self.w.steps-k<self.w.sensor_steps or str(sample['model_version']) not in (str(self.b.sequence),f'belief_{self.b.sequence}'):
            raise ValueError('native sensor or model mismatch')
        state=np.asarray(sample['estimated_state'])
        x=self.sample(ts)
        if not np.isfinite(state).all() or not sample['human_motion_valid']:
            raise ValueError('invalid native state')
        d=min(DT,(limit-k)*self.w.dt)
        offset=state[:2]-x.q_rad
        margin=abs(state[2:]-x.dq_rad_s)*d+.5*(self.A+self.lim.acceleration)*d*d
        for item in guards:
            if item and self.node(ts) is not None and item['t']<self.node(ts)['t']-1e-9:
                continue
            if item and not self.covers(item,offset,margin,ts):
                events.append(dict(event='native_offset_reject',source=ts,offset=offset.tolist(),margin=margin.tolist(),lo=item['p'].low.tolist(),hi=item['p'].high.tolist()))
                raise ValueError('native reserve exceeds certified offset')
        return k+self.w.sensor_steps

    def covers(self,item,offset,margin,ts):
        from light_packet import qbox
        from fractions import Fraction
        packet=item['p']
        lo,hi=item.get('offset_proof',(packet.low,packet.high)) if ts>=item.get('proof_since',-math.inf)-1e-10 else (packet.low,packet.high)
        if self.fast_native:
            from service5 import within
            lowest,highest=offset-margin,offset+margin
            match=within(lo,hi,lowest,highest)
        else:
            match=np.all(lo<=offset-margin) and np.all(hi>=offset+margin)
        if match:
            return True
        for low,high in packet.preview_bands:
            if (within(low,high,lowest,highest) if self.fast_native else
                np.all(low<=offset-margin) and np.all(high>=offset+margin)):
                item.update(offset_proof=(low,high),proof_since=-math.inf)
                return True
        if hasattr(self,'quick_box'):
            elapsed=max(0.,ts-item['t'])
            if item['kind'] in ('BRAKE','CONTINUE35'):
                elapsed+=H+item.get('shift',0)*.00025
            for pad in (.001,0.):
                low=np.nextafter(offset-margin-pad,-np.inf)
                high=np.nextafter(offset+margin+pad,np.inf)
                remaining=packet.remaining_boxes
                # After the entire path ends, the last cell conservatively
                # encloses the stationary endpoint. Keep it in the proof.
                if all(self.quick_box(box,low,high) or all(self.quick_box(cell,low,high)
                       for index,(end,cell) in enumerate(cells)
                       if end>elapsed+1e-10 or (index==7 and pos==len(remaining)-1))
                       for pos,(end,box,cells) in enumerate(remaining)
                       if end>elapsed+1e-10 or pos==len(remaining)-1):
                    item.update(offset_proof=(low,high),proof_since=ts)
                    return True
            return False
        # Revalidate only geometry/ROM on the same normal and endpoint brake.
        # Neither plan source, motion/mechanics certificate nor clock changes.
        for pad in (.004,0.):
            low=np.nextafter(offset-margin-pad,-np.inf)
            high=np.nextafter(offset+margin+pad,np.inf)
            def valid(box):
                return self.absolute_box(box,low,high)
            ok=valid(packet.stop_path_box)
            if not ok and pad==0.:
                # Prove only remaining reachable pieces. Fine dyadic cells
                # preserve coupled hip/knee geometry lost in a merged box.
                elapsed=max(0.,ts-item['t'])
                if item['kind'] in ('BRAKE','CONTINUE35'):
                    elapsed+=H+item.get('shift',0)*.00025
                begin=0.
                ok=True
                for piece,box in packet.path_pieces:
                    if begin+piece.duration>elapsed+1e-10 and not valid(box):
                        cells=getattr(piece,'_p43_cells',None)
                        if cells is None:
                            cells=[qbox(piece,Fraction(j,8),Fraction(j+1,8)) for j in range(8)]
                            object.__setattr__(piece,'_p43_cells',cells)
                        if any(not valid(b) for j,b in enumerate(cells) if begin+piece.duration*(j+1)/8>elapsed+1e-10):
                            ok=False
                            break
                    begin+=piece.duration
                # Once the brake is settled the loaded endpoint still needs
                # its own position/offset proof.
                if ok and elapsed>=begin-1e-10:
                    q=packet.brake_grid.at(packet.brake_grid.count).q_rad
                    ok=valid(np.column_stack((np.nextafter(q,-np.inf),np.nextafter(q,np.inf))))
            if ok:
                item['offset_proof']=(low,high)
                item['proof_since']=ts
                events.append(dict(event='offset_proof',id=item['id'],sample=ts,source=packet.source,lo=low.tolist(),hi=high.tolist()))
                return True
        return False

    def absolute_box(self,box,low,high):
        """Reuse interval proofs for the immutable OFF geometry and ROM."""
        from light_packet import check_box
        lower=np.nextafter(box[:,0]+low-8*np.spacing(np.maximum(1.,abs(box[:,0])+abs(low))),-np.inf)
        upper=np.nextafter(box[:,1]+high+8*np.spacing(np.maximum(1.,abs(box[:,1])+abs(high))),np.inf)
        a,b,c,d=lower[0],upper[0],lower[1],upper[1]
        if any(x<=a and y>=b and z<=c and t>=d for x,y,z,t in self.proved_boxes):
            return True
        for scale in (128,512):
            key=(scale,math.floor(a*scale),math.ceil(b*scale),math.floor(c*scale),math.ceil(d*scale))
            if key not in self.box_cache:
                _,x,y,z,t=key
                wide=np.array([[x,y],[z,t]])/scale
                ok=check_box(wide,self.sch.clearance_evaluator.envelope,self.rom,0.,0.,0.)
                if len(self.box_cache)>4096:self.box_cache.clear()
                self.box_cache[key]=ok
                if ok:
                    self.proved_boxes=self.proved_boxes[-31:]+[(x/scale,y/scale,z/scale,t/scale)]
            if self.box_cache[key]:return True
        return check_box(box,self.sch.clearance_evaluator.envelope,self.rom,low,high,0.)

    def node(self, t):
        if self.backup and t>=self.backup['t']-1e-10:
            return self.backup
        for n in reversed(self.nodes):
            if t >= n['t']-1e-10:
                return n

    def sample(self,t):
        n = self.node(t)
        if n is None:
            return self.rest
        dt = max(0., t-n['t'])
        if dt > n['s'].duration_s + 1e-9 and n['kind'] not in ('BRAKE','MPC_REST'):
            raise ValueError('normal sample outside certified interval')
        index=round(dt/.00025)
        if abs(index*.00025-dt)>1e-8:
            raise ValueError('reference query outside native lattice')
        grid=n['p'].brake_grid if n['kind'] in ('BRAKE','CONTINUE35') else n['p'].normal_grid
        k=min(index+n.get('shift',0),grid.count)
        if self.fast_native:
            from service5 import grid_at
            return grid_at(self.recent_grid,grid,k)
        return grid.at(k)

    def ready(self,t):
        receipt = self.endpoint_receipt
        segment = self.node(t) or self.rest_packet
        if not (self.terminal and segment and segment['kind'] == 'MPC_REST' and receipt
                and receipt.get('applied') and receipt.get('supervisor_mode') == 'TRACK'
                and receipt.get('p43_mode') == 'MPC_REST'
                and receipt.get('p43_segment') == segment['id'] and receipt.get('native_steps', 0) > 0):
            return False
        end = segment['s'].sample(segment['s'].duration_s)
        return bool(np.array_equal(receipt['q_ref_rad'], end.q_rad)
                    and np.array_equal(receipt['dq_ref_rad_s'], end.dq_rad_s)
                    and np.array_equal(receipt['p43_ddq'], end.ddq_rad_s2)
                    and np.all(end.dq_rad_s == 0) and np.all(end.ddq_rad_s2 == 0))

    def issue(self,L,target,now):
        x = self.sample(target)
        obs, interface, split = (L[k] for k in ('observation','interface','split'))
        state=L['state']
        source=float(obs.sample_timestamp_s)
        if (source != L['measurement'].sample_time_s or source != split.sample_timestamp_s
                or not split.human_motion_valid or obs.human_model_version != f'belief_{self.b.sequence}'):
            raise ValueError('M0_SOURCE_OR_MODEL_MISMATCH')
        residual=None
        if not os.getenv('P44_WORKER_RESIDUAL'):
            residual,_=measured_residual(self.r['model'],obs,interface,split.human_motion_acceleration_rad_s2)
        kw=dict(x=x,observed=(state[:2],state[2:],split.human_motion_acceleration_rad_s2),wrench=np.r_[interface.measured_force_world_n,interface.measured_moment_world_nm],phase=self.coords,limits=self.lim,task_phase=self.phase,belief_bytes=self.raw,scheduler=self.sch,residual=residual,offset=state[:2]-self.sample(source).q_rad,epoch_s=target,source=source,task_elapsed=target-self.task_start)
        kw['discard_prior']=self.retry_from_release
        self.retry_from_release=False
        self.req=self.life.request('TASK',source,asynchronous=True)
        tic=clock()
        blob=pickle.dumps(kw,protocol=5)
        self.life.mark(self.req,'enqueue_ns')
        sent=clock()
        inject=(lane=='D1' and self.n==int(os.getenv('P43_DROP_INDEX','32'))) or (
            os.getenv('P44_FAULT')=='delay' and self.n==int(os.getenv('P44_FAULT_INDEX','4')))
        fork=self.w.source_ns(target)
        deadline=fork-DELIVERY_RESERVE_NS
        self.future=worker.service.submit(solve,lane,self.n,blob,self.key,deadline,inject)
        snapshots.append(blob)
        self.target=target
        self.row=dict(event='request',id=self.req.request_id,index=self.n,target=target,source=source,serialize_ns=sent-tic,sent=sent,inject=inject,retry=kw["discard_prior"],deadline_ns=deadline,target_ns=fork,capture_ns=self.w.source_ns(source))
        if self.n==0:
            self.start_cutoff=source+.090
        events.append(self.row)
        jobs.append((self.row,self.future))
        # Per-request single publisher. Discarding a request disconnects its
        # mailbox; a callback cannot change the active plan or write torque.
        mailbox={}
        self.mailbox=mailbox
        def received(future,row=self.row):
            row['ipc_ready']=clock()
            if os.getenv('P44_PIN'):
                # Future.add_done_callback may invoke synchronously on the
                # submitting owner if already complete. Never repin that thread.
                import threading
                if threading.current_thread() is not threading.main_thread():
                    os.sched_setaffinity(0,{6})
            if future.cancelled():
                return
            payload,err,begin,end=future.result()
            try:
                decoded=(None,None) if err else pickle.loads(payload)
            except (ValueError,TypeError,pickle.UnpicklingError) as exc:
                decoded,err=(None,None),repr(exc)
            row.update(worker_start=begin,worker_end=end,error=err,packet_bytes=len(payload or b''),
                       staged_ns=clock())
            mailbox['result']=decoded
        self.future.add_done_callback(received)
        self.result=None

    def offer_next(self,L,now):
        lookahead_ms=int(os.environ.get('P44_LOOKAHEAD_MS','85'))
        initial_steps=min(15,lookahead_ms//5-1)
        target=(self.nodes[-1]['t']+(.035 if self.nodes[-1]['kind']=='CONTINUE35' else H)) if self.nodes else self.w.origin_physics_s+(self.w.steps//20+initial_steps)*DT
        if target-L['observation'].sample_timestamp_s<=lookahead_ms/1000.+.0001:
            self.issue(L,target,now)

    def collect(self):
        if self.result is None and 'result' in self.mailbox:
            self.row['collected']=clock()
            self.life.mark(self.req,'worker_start_ns',self.row['worker_start'])
            self.life.mark(self.req,'compute_finish_ns',self.row['worker_end'])
            self.result=self.mailbox['result']
            packet=self.result[0]
            if packet is not None:
                fault=os.getenv('P44_FAULT') if self.n==int(os.getenv('P44_FAULT_INDEX','4')) else None
                if os.getenv('P44_SINGLE') and self.row.get('retry'):fault=None
                if fault=='model':packet.key=('invalid',)
                if fault=='stale':packet.source-=.101
                if (packet.key!=self.key or packet.source!=self.req.source_sample_time_s
                        or clock()-self.w.source_ns(packet.source)>=100_000_000):
                    self.row['invalid_result']='identity_or_age'
                    self.result=(None,None)

    def tick(self,L):
        t=float(self.w.plant.data.time)
        phase=L['task_state'].phase
        state=L['state']
        obs=L['observation']
        source=obs.sample_timestamp_s
        if not (L['measurement'] is self.r['measurement_layer'].current and source==L['measurement'].sample_time_s and obs.human_model_version==f'belief_{self.b.sequence}' and L['belief'].sequence==self.b.sequence and self.r['model'] is self.model):
            raise ValueError('state identity')
        if phase is not self.phase:
            if self.phase is not None:
                if not self.ready(t) or self.req is not None:
                    raise ValueError('phase changed with moving reference')
                self.rest=self.sample(t)
                if self.nodes:
                    self.rest_packet=self.nodes[-1]
                self.nodes.clear()
            self.phase=phase
            self.terminal=phase.value=='HOLD'
            if not self.terminal:
                self.endpoint_receipt=None
            self.coords=Phase(self.rest.q_rad,self.spec.start_return_target_rad if phase.value=='RETURN' else self.spec.outbound_goal_target_rad)
        x=self.sample(t)
        if self.braking and self.nodes:
            stopped_at=self.nodes[-1]['t']+self.nodes[-1]['s'].duration_s-self.nodes[-1].get('shift',0)*.00025
            for sample in self.w.sampled_estimates[self.stop_cursor:]:
                ts=sample['sample_time_s']
                if ts < stopped_at:
                    continue
                slow=np.all(abs(np.asarray(sample['estimated_state'])[2:])<=self.spec.joint_velocity_completion_tolerance_rad_s)
                self.hold_since=(ts if self.hold_since is None else self.hold_since) if slow else None
            self.stop_cursor=len(self.w.sampled_estimates)
            last=self.closed_stop_receipt
            if self.hold_since is not None and source-self.hold_since>=.5 and last is not None and last.get('native_steps')==20 and last['p43_sample']>=stopped_at:
                events.append(dict(event='loaded_stop',time=t,hold_since=self.hold_since,last_closed=last['receipt_index'],steps=last['native_steps']))
                raise ValueError('CENSORED_LOADED_STOP')
        if self.req is None and not self.terminal and not self.braking:
            self.offer_next(L,t)
        proposed=None
        installing=None
        reserve=False
        if self.req is not None:
            self.collect()
            slack=(self.w.source_ns(self.target)-clock())/1e9
            if self.result and self.result[0] is not None and .005<slack<=.065:
                p,row=self.result
                gap=max(abs(jet(self.sample(self.target))-jet(p.normal_grid.at(0))))
                if gap>1e-10 or p.key!=self.key or p.source!=self.req.source_sample_time_s or p.normal.candidate.phase!=phase or not np.allclose(p.normal.candidate.phase_goal_rad,self.coords.goal,rtol=0,atol=1e-12):
                    raise ValueError('packet identity, goal or fixed-knot C2')
                proposed=dict(t=self.target,s=p.normal,p=p,kind='MPC_REST' if row.get('normal_rest') else row['mode'],id=self.req.request_id)
                self.row.update(gap=gap,mode=row['mode'],origin=jet(p.normal_grid.at(0)).tolist(),decision=row,low=p.low.tolist(),high=p.high.tolist())
                installing=self.req
                self.after_activation=(installing,L)
                self.r['plan_to_activate']=installing
                self.r['activation_validator']=lambda:dict(feasible=True,phase_deadline_physics_s=self.task_start+L['task_timeout_s'],schedule_duration_s=self.target-t+H)
            elif self.backup is not None and (slack<=.010 or (self.result and self.result[0] is None)):
                self.row['disposition']='DEFAULT_BRAKE'
                self.life.discard(self.req,'CANCELLED','PREARMED_DEFAULT_BRAKE')
                self.req=None
                path=self.backup
                if (lane=='MPC' and self.nodes[-1]['kind']=='MPC' and len(path['s'].plan.pieces)==2
                        and abs(path['s'].plan.pieces[0].duration-.035)<1e-12 and t<path['t']+.035-.010):
                    self.nodes=self.nodes[-1:]+[dict(path,kind='CONTINUE35')]
                    self.backup=dict(path,t=path['t']+.035,shift=140)
                    self.retry_from_release=True
                    self.row['disposition']='FINITE_RELEASE'
                    events.append(dict(event='release',id=path['id'],knot=path['t'],alternate=self.backup['t'],time=t,receipt=path['armed_receipt']))
                    self.offer_next(L,t)
                else:
                    self.nodes=self.nodes[-1:]+[path]
                    self.braking=True
                    self.stop_cursor=len(self.w.sampled_estimates)
                    events.append(dict(event='brake_latch',host=clock(),id=path['id'],knot=path['t'],time=t,receipt=path['armed_receipt']))
                    self.backup=None
                x=self.sample(t)
            elif (self.backup is None and slack<=.026) or (self.result and self.result[0] is None):
                if not self.nodes:
                    if slack<=.010 or (self.result and self.result[0] is None):
                        self.row['disposition']='MISSED_OR_REJECTED'
                        self.life.discard(self.req,'CANCELLED','P43_STARTUP_MISS')
                        self.req=None
                        raise ValueError('STARTUP_RESULT_UNAVAILABLE')
                else:
                    old=self.nodes[-1]
                    stop=old['p'].stops[-1]
                    if max(abs(jet(self.sample(self.target))-jet(old['p'].brake_grid.at(0))))>1e-10:
                        raise ValueError('brake C2')
                    proposed=dict(t=self.target,s=stop,p=old['p'],kind='BRAKE',id=old['id'])
                    reserve=True
        n=self.node(t)
        check_at=clock()
        if not np.isfinite(state).all() or np.any(state[:2]<self.rom[:,0]) or np.any(state[:2]>self.rom[:,1]) or self.sch.clearance_evaluator.evaluate(state[:2])<0:
            raise ValueError('current state or geometry')
        split=L['split']
        if not split.human_motion_valid or not np.isfinite(split.human_motion_acceleration_rad_s2).all():
            raise ValueError('acceleration unavailable')
        if np.any(abs(state[2:]-x.dq_rad_s)+self.lim.velocity>self.V) or np.any(abs(split.human_motion_acceleration_rad_s2-x.ddq_rad_s2)+self.lim.acceleration>self.A):
            raise ValueError('tracking reserve')
        sensed=self.sample(source)
        speed=abs(state[2:]-sensed.dq_rad_s)
        bound=self.A+self.lim.acceleration
        offset=state[:2]-sensed.q_rad
        lease=LEASE
        last=proposed or self.backup or (self.nodes[-1] if self.nodes else self.rest_packet)
        for item in (n or self.rest_packet,last if last is not n else None):
            if item is not None:
                p=item['p']
                d=min(LEASE,max(DT,t-source+.010))
                if not self.covers(item,offset,speed*d+.5*bound*d*d,source):
                    if not self.covers(item,offset,speed*DT+.5*bound*DT*DT,source):
                        raise ValueError('current offset and stopping path not certified')
                low,high=item.get('offset_proof',(p.low,p.high))
                room=np.minimum(offset-low,high-offset)
                if np.any(room<=0):
                    raise ValueError('offset outside certificate')
                legal=2*room/(speed+np.sqrt(speed**2+2*bound*room))
                lease=min(lease,float(np.min(legal)))
        if lease<DT or source+lease<t+1e-9:
            raise ValueError('offset reserve under one service')
        # Last precommitted packet covers the common prefix. The new epoch
        # cannot be moved. A receipt too late to install its prefix is rejected.
        end=(min(source+.040,self.start_cutoff) if last is None and phase.value!='HOLD' else source+LEASE)
        if last is not None:
            span=last['s'].duration_s-last.get('shift',0)*.00025
            if last['kind'] in ('BRAKE','MPC_REST'):
                span+=1.5
            end=min(end,last['t']+span)
        end_step=math.floor((end-self.w.origin_physics_s)/self.w.dt+1e-7)
        check_end=clock()
        # The first tube is proved from the command's actual measurement. If it
        # cannot last to hard expiry, require fresh native guards before it ends.
        until=math.floor((source+lease-self.w.origin_physics_s)/self.w.dt+1e-7)
        first_check=(until//self.w.sensor_steps)*self.w.sensor_steps if until<end_step else math.inf
        def before(r):
            nonlocal first_check
            if self.w.steps>=end_step or (proposed and (self.w.plant.data.time>=proposed['t']-1e-10 or clock()>=self.w.source_ns(proposed['t']))):
                events.append(dict(event='commit_expiry',step=self.w.steps,end_step=end_step,
                                   host=clock(),target_ns=self.w.source_ns(proposed['t']) if proposed else None,
                                   sample_ns=self.w.source_ns(source)))
                raise ValueError('missed legal prefix or source lease')
            if self.w.steps>=first_check:
                first_check=self.sensor_tube((n or self.rest_packet,last),end_step)
            if r.get('supervisor_mode')!='TRACK':
                raise ValueError('continuous authority revoked by supervisor')
            if n is not None and n['kind'] not in ('BRAKE','CONTINUE35') and not n.get('first_write') and self.w.clock()-self.w.source_ns(n['p'].source)>=100_000_000:
                events.append(dict(event='first_age_reject',id=n['id'],age_ms=(clock()-self.w.source_ns(n['p'].source))/1e6))
                raise ValueError('stale first suffix write')
        self.r['pilot41_effective_check']=before
        def commit(r):
            self.limit=end_step
            self.recheck_step=first_check
            if self.fast_native:self.w.p5_next_check=min(end_step,first_check)
            self.guards=(n or self.rest_packet,last if last is not n else None)
            r.update(p43_sample=t,p43_mode=n['kind'] if n else 'HOLD',p43_segment=n['id'] if n else None,p43_ddq=x.ddq_rad_s2.copy(),p43_check_ns=check_end-check_at,p43_end_step=end_step,p43_sensor_checks=0)
            if n is not None and n['kind']=='BRAKE':
                self.closed_stop_receipt=self.last_stop_receipt
                self.last_stop_receipt=r
            if n is not None:
                n['first_write']=True
                if n['kind']=='MPC_REST' and t>=n['t']+H-1e-10:
                    self.endpoint_receipt=r
            if proposed:
                if reserve:
                    self.backup=proposed
                    proposed['armed_receipt']=r['receipt_index']
                else:
                    keep=[item for item in self.nodes if source<item['t']<proposed['t']-1e-10]
                    at_source=self.node(source)
                    self.nodes=([at_source] if at_source is not None and at_source['t']<proposed['t']-1e-10 else [])+keep+[proposed]
                    self.backup=None
                    self.terminal=proposed['kind']=='MPC_REST'
                    self.n+=1
                    self.req=None
                events.append(dict(event='reserve' if reserve else 'armed',kind=proposed['kind'],id=proposed['id'],knot=proposed['t'],sample=t,receipt=r['receipt_index'],effect=r['start_physics_s']))
        self.r['reference_progress_commit']=commit
        return x,self.label

