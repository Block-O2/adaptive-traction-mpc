"""Start the planner before the plant is created. IPC never includes a runtime or a plant."""
import os
import multiprocessing as mp
import pickle
import time
import hashlib
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor
service=None
policy=None
history=[]
deadline_ns=None

def initialize(arm):
    global policy
    from light_policy import LocalPolicy
    policy=LocalPolicy(arm)

def ready():
    import os
    if os.getenv('P42_WARM'):
        os.sched_setaffinity(0,{4})
        from pathlib import Path
        path=Path(__file__).resolve().parents[2]/'single_layer_force_mpc_v01_pilot4_1/measurements/sci_v2/inputs.pkl'
        with path.open('rb') as f:kw=pickle.loads(pickle.load(f)[0])
        policy(**kw)
        initialize(policy.arm)
    return time.monotonic_ns()

def check_budget():
    if deadline_ns is not None and time.monotonic_ns()>=deadline_ns:
        raise TimeoutError("PLANNER_HANDOFF_BUDGET")

def compute(blob,expires):
    global deadline_ns,policy
    arrived=time.monotonic_ns()
    deadline_ns=expires
    try:
        check_budget()
        kw=pickle.loads(blob)
        if kw.pop('_fresh_start',False):initialize(policy.arm)
        source_owner=kw.pop('_source_owner',None)
        from native_integration import model_key
        key=kw.pop('_original_key')
        raw=kw.pop('_belief_blob')
        if hashlib.sha256(raw).hexdigest()!=key[1]:raise ValueError('MODEL_TRANSPORT_DIGEST')
        kw['belief']=pickle.loads(raw)
        decoded=model_key(kw['belief'],kw['scheduler'].clearance_evaluator)
        if (decoded[0],decoded[2])!=(key[0],key[2]):raise ValueError('MODEL_OR_GEOMETRY_TRANSPORT')
        map_args=kw.pop('_map_args',None)
        packet,row=policy(**kw)
        if map_args is not None:
            from traction_mpc_stage5.human_waypoint_shadow import HumanWaypointMPCShadowContractV1
            spec,allocator=pickle.loads(map_args)
            contract=HumanWaypointMPCShadowContractV1(spec,kw['belief'].human_model(),allocator)
            mapped=[]
            for n in range(9):
                check_budget()
                if n in (1,3,5,7):
                    mapped.append(None)
                    continue
                x=packet.normal.sample(min(n*.005,packet.normal.duration_s))
                candidate=replace(packet.normal.candidate,q_waypoint_rad=x.q_rad,dq_waypoint_rad_s=x.dq_rad_s)
                mapped.append(contract.prepare(candidate))
        row['source_owner']=source_owner
        if packet.key!=decoded:raise ValueError('WORKER_CERTIFICATE_IDENTITY')
        packet=replace(packet,key=key)
        if map_args is not None:packet.mappings=(map_args,mapped)
        check_budget()
        output=pickle.dumps((packet,row),protocol=5)
        return output,None,arrived,time.monotonic_ns()
    except Exception as err:
        return None,repr(err),arrived,time.monotonic_ns()
    finally:
        deadline_ns=None

def start():
    global service
    # Fresh single-threaded launcher, frozen imports initialized, no plant constructed.
    service=ProcessPoolExecutor(1, mp_context=mp.get_context("fork"),initializer=initialize,initargs=(os.environ.get("P5_ARM","C3"),))
    service.submit(ready).result()

def submit_plan(snapshot,expires):
    begin=time.monotonic_ns()
    blob=pickle.dumps(snapshot,protocol=5)
    sent=time.monotonic_ns()
    result,error,arrive,end=service.submit(compute,blob,expires).result()
    returned=time.monotonic_ns()
    history.append(dict(source=snapshot["source"],serialize_ms=(sent-begin)/1e6,
        dispatch_ms=(arrive-sent)/1e6,worker_ms=(end-arrive)/1e6,return_ms=(returned-end)/1e6,
        input_bytes=len(blob),output_bytes=len(result or b""),error=error))
    if error:raise RuntimeError(error)
    if expires is not None and returned>=expires:raise RuntimeError("LATE_IPC_RETURN")
    return pickle.loads(result)
