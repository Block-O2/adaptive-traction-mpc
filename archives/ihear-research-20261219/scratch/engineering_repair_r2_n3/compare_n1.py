"""Reconcile the two observed runs and draw only their measured intervals."""
import json,pstats
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

root=Path(__file__).resolve().parent
out=root/'evidence'
read=lambda p:json.loads(p.read_bytes())
comparison=[]
fig,axes=plt.subplots(2,2,figsize=(10,6.7),layout='constrained')
for tag,label,color,style in [('reproduced','R2-N','#828995','--'),('nominal_n1','R2-N.1','#14677c','-')]:
    folder=out/'runs'/tag
    data=np.load(folder/'physical.npz')['samples']
    times=data[:,0]-data[0,0]
    rec=read(folder/'receipts.json')[1:]
    assert all(r['applied'] and r['supervisor_mode']=='TRACK' for r in rec)
    ts=np.array([r['start_physics_s'] for r in rec])-data[0,0]
    plans=read(folder/'plans.json')
    assert read(folder/'authority.json')['revoked']
    assert not any(read(out/'measurements'/tag/'identifier_calls.json').values())
    sums=[]
    for row in plans:
        c=None
        if row['selected'] is not None:
            c=[row['pred']/200,.01*row['ra'],.02*row['rj'],-.15*row['progress']]
            assert abs(sum(c)-row['cost'])<1e-12
        sums.append(dict(time=row['task_elapsed'],action=row['selected'],J_terms=c,J=row.get('cost'),
                        rank=row.get('rank'),pool=row['pool'],min_shank=row.get('model_gap_lower_m',{}).get('distal_shank_m'),
                        rejected=len(row['rejected']),next=row.get('next_geometry')))
    stats=pstats.Stats(str(folder/'task.prof')).stats
    profile={f'{Path(f).stem}.{k}':dict(n=v[1],total_ms=v[3]*1e3) for (f,l,k),v in stats.items()
             if (Path(f).stem,k) in {('physical_candidate','inspect_candidate'),('physical_candidate','gap_bounds'),
                 ('local_shank','next_shank'),('light_policy','components'),('_minimize','minimize')}}
    comparison.append(dict(tag=tag,table=sums,profile=profile))
    for i,ax in enumerate(axes[0]):
        ax.plot(times,np.rad2deg(data[:,25+i]),style,color=color,lw=2,label=label+' joint')
        ax.plot(ts,np.rad2deg([r['q_ref_rad'][i] for r in rec]),linestyle='none',
                marker='o' if tag=='reproduced' else '.',ms=4,color=color,fillstyle='none',label=label+' waypoint')
        ax.set_ylabel(('Hip','Knee')[i]+' (deg)')
    axes[1,0].plot(times,np.linalg.norm(data[:,31:34],axis=1),style,color=color,lw=2,label=label)
    axes[1,1].plot(times,data[:,3]*1000,style,color=color,lw=2,label=label+' physical shank')
    if tag=='reproduced':
        baseline_data=data
    else:
        assert np.array_equal(data,baseline_data[:len(data)])
axes[1,0].set_ylabel('Cuff force (N)')
axes[1,1].set_ylabel('Bed clearance (mm)')
for ax in axes.flat:
    ax.axvline(.2,lw=.8,color='#984522',ls=':')
    ax.grid(axis='y',alpha=.2)
    ax.set_xlabel('TASK time (s)')
    ax.legend(fontsize=7)
fig.suptitle('Nominal C3  |  identical physical prefix through 0.200 s')
fig.savefig(out/'nominal_trajectory.png',dpi=150)
(out/'comparison.json').write_text(json.dumps(comparison,indent=2,allow_nan=False))

