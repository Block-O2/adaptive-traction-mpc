"""Reconstruct eight frozen failure windows and compare inclusive numerical guards."""
from pathlib import Path
import json,pickle,gzip,sys,os,itertools
import numpy as np
from types import SimpleNamespace as NS
sys.path.insert(0,str(Path(__file__).resolve().parent/'controller'))
from baseline import rt
import light_packet as lp
from grid43 import Grid
from service5 import within,grid_at
data=Path(os.environ['P43_DATA'])
hist=data.parent.parent/'single_layer_force_mpc_v01_pilot4_4'
read=lambda p:json.loads(p.read_text())
frozen=('host_frozen_repeat1','host_frozen_repeat2','host_repair14','host_repair15','host_repair16','host_matrix01','host_matrix04','host_matrix06')
def verify(tag):
    d=hist/'measurements'/tag
    au=read(d/'audit43.json');ev=read(d/'provider.json')
    with gzip.open(d/'wall.json.gz','rt') as f: w=json.load(f)
    positive=[v for v in w['command_receipts'] if v.get('applied') and v.get('native_steps',0)>0]
    wr=positive[-12:];ns=w['native_states_evaluation_only'][-120:]
    req=[v for v in ev if v['event']=='request'];arts=pickle.loads((d/'requests44.pkl').read_bytes());assert len(arts)==len(req)
    last=req[-1];t=last['target_ns']
    snap=dict(tag=tag,status=au['status'],last_attempt=read(d/'last_attempt43.json'),last_requests=req[-4:],last_events=ev[-10:],last_commands=wr,last_native=ns,
        slack_ms=[(t-last[k])/1e6 if k in last else None for k in ('worker_end','staged_ns','collected')],lease_ms=au['lease_overrun_ms'],backlog=au['backlog'],current=au['cost']['current'],stops=au['loaded_stops'],last_age=au['suffix_age'],tail_ms=au['unsimulated_tail_ms'])
    bounds=grids=roundtrip=guard=wrong=outside=rejects=0
    for i,(e,blob) in enumerate(zip(req,arts)):
        if e.get('mode')!='MPC' or 'origin' not in e:continue
        if i>3 and i<len(req)-12:continue
        kw=pickle.loads(blob);lim=kw['limits'];q,v,a=np.array(e['origin']).reshape(3,2);j=np.array(e['decision']['selected'])
        x=NS(q_rad=q,dq_rad_s=v,ddq_rad_s2=a)
        cand=rt._candidate('guard5',kw['task_phase'],kw['scheduler'].spec.outbound_goal_target_rad,np.zeros(2),kw['scheduler'].spec)
        normal=lp.schedule([lp.jerk_piece(x,j,.05)],cand)
        stop=lp.brake(normal.sample(.05),lim,cand)
        for s in (normal,stop):
            grid=Grid(s);cache={}
            for k in range(grid.count+1):
                ref=grid.at(k);v0=grid_at(cache,grid,k);v1=grid_at(cache,grid,k)
                for attr in ('q_rad','dq_rad_s','ddq_rad_s2'):
                    wrong+=int(not np.array_equal(getattr(ref,attr),getattr(v1,attr)))
                grids+=1;roundtrip+=int(v0 is v1)
        low,high=np.array(e['low']),np.array(e['high'])
        for edge in (low,high,(low+high)/2):
            for axis,shift in itertools.product((0,1),(-np.inf,np.inf)):
                off=edge.copy();off[axis]=np.nextafter(off[axis],shift)
                for margin in (np.zeros(2),(high-low)/2,abs(v)*.005):
                    l=off-margin;h=off+margin;before=bool(np.all(low<=l) and np.all(high>=h))
                    wrong+=int(bool(within(low,high,l,h))!=before);bounds+=1;outside+=int(not before)
    for e in ev:
        if e['event']=='native_offset_reject':
            off,margin,lo,hi=[np.array(e[k]) for k in ('offset','margin','lo','hi')]
            flag=within(lo,hi,off-margin,off+margin); rejects+=int(not flag);wrong+=int(bool(flag))
    for row in positive:
        end=row.get('p43_end_step')
        if end is None:continue
        beg=round((row['start_physics_s']-w['origin_physics_s'])/.00025)
        for check in (beg,beg+20,end-1,end,float('inf')):
            for ix in (beg,end-1,end,end+1):
                before=(ix>=end,ix>=check and ix<end)
                after=(False,False) if ix<min(end,check) else (ix>=end,ix>=check and ix<end)
                wrong+=int(before!=after);guard+=1
    dest=data/'failure_snapshots';dest.mkdir(exist_ok=True)
    (dest/(tag+'.json')).write_text(json.dumps(snap))
    return dict(tag=tag,polynomial_points=grids,cache_hits=roundtrip,bands=bounds,outside=outside,real_offset_rejections=rejects,deadline_checks=guard,mismatch=wrong)
out=[verify(tag) for tag in frozen]
(data/'guard_equivalence5.json').write_text(json.dumps(out,indent=1))
print(out)
assert not any(x['mismatch'] for x in out)

