"""Validate the native interval shortcut on recorded trajectory subboxes."""
import json,pickle,sys,hashlib,os,time
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'controller'))
from baseline import rt,np
import light_packet as lp
import geometry_fast44,geometry41,bernstein42
data=Path(os.environ['P43_DATA'])
prev=data.parent/'single_layer_force_mpc_v01_pilot4_3'
snap=pickle.loads(pickle.loads((data/'measurements/sci_reference/inputs.pkl').read_bytes())[0])
sch,lim=snap['scheduler'],snap['limits']
rom=np.column_stack((np.maximum(lim.rom[:,0],np.asarray(sch.spec.q_bounds_rad)[:,0]),
                     np.minimum(lim.rom[:,1],np.asarray(sch.spec.q_bounds_rad)[:,1])))
exact=lp.check_box
rawbox=lp.qbox
bernstein42.install()
import integer_boxes44
integer_boxes44.install()
lp.geometry=geometry41.geometry
counts=geometry_fast44.install()
env=sch.clearance_evaluator.envelope
quick=geometry_fast44.for_owner(env,rom)
results=[]
for tag in ('D1_repeat','MPC_09','MPC_10','host_fast01'):
    base=prev if not tag.startswith('host') else data
    events=json.loads((base/'measurements'/tag/'provider.json').read_text())
    tally=dict(tag=tag,positive=0,rejected=0,different=0,boxes=0,coordinate_mismatch=0,offset_boundary_rejects=0,quick_unsound=0,conservative_declines=0,band_edge=0,rom_edge=0)
    for r in events:
        if r['event']!='request' or 'origin' not in r or r['mode'] not in ('D1','MPC'):continue
        q,v,a=np.asarray(r['origin']).reshape(3,2)
        x=SimpleNamespace(q_rad=q,dq_rad_s=v,ddq_rad_s2=a)
        j=np.asarray(r['decision']['selected'])
        dur=.050 if tag.startswith('host') else .040
        candidate=rt._candidate('regression',snap['task_phase'],sch.spec.outbound_goal_target_rad,np.zeros(2),sch.spec)
        normal=lp.schedule([lp.jerk_piece(x,j,dur)],candidate)
        stop=lp.brake(normal.sample(dur),lim,candidate)
        bands=[(r['low'],r['high'])]
        bands.extend((e['lo'],e['hi']) for e in events if e['event']=='offset_proof' and e['id']==r['id'])
        bands=bands[:3]+[(np.ones(2)*4,np.ones(2)*4)]
        for piece in (*normal.plan.pieces,*stop.plan.pieces):
            for ix in range(8):
                l,h=Fraction(ix,8),Fraction(ix+1,8)
                box=lp.qbox(piece,l,h)
                tally['boxes']+=1
                tally['coordinate_mismatch']+=int(not np.array_equal(box,rawbox(piece,l,h)))
                # A signed displacement just beyond joint one's legal ROM at
                # this actual subcell. Evaluate the original and native decisions.
                edge=np.array([np.nextafter(rom[0,0]-box[0,0],-np.inf),0.])
                assert not lp.check_box(box,env,rom,edge,edge,0.)
                tally['rom_edge']+=1
                for low,high in bands:
                    low,high=np.asarray(low),np.asarray(high)
                    truth=exact(box,env,rom,low,high,0.)
                    actual=lp.check_box(box,env,rom,low,high,0.)
                    tally['positive' if actual else 'rejected']+=1
                    q=quick(tuple(map(float,box.flat)),low,high)
                    tally['quick_unsound']+=int(q and not truth)
                    tally['conservative_declines']+=int(truth and not q)
                    tally['different']+=int(actual!=truth)
                    if low[0]==4 and not actual:tally['offset_boundary_rejects']+=1
        packet=lp.Packet(normal,(stop,),np.asarray(r['low']),np.asarray(r['high']),None,r['source'])
        assert packet.in_band(packet.low) and packet.in_band(packet.high)
        outside=packet.low.copy()
        outside[0]=np.nextafter(outside[0],-np.inf)
        assert not packet.in_band(outside)
        tally['band_edge']+=3
    results.append(tally)
(root_out:=data/'guard_subboxes_final.json').write_text(json.dumps(dict(results=results,fast_path=counts),indent=1))
assert not any(r['different'] or r['coordinate_mismatch'] or r['quick_unsound'] for r in results)
