"""Matched comparisons, candidate ledger, and independent audit after ranking."""
from search import *
from mathcheck import exact_jets
import pandas as pd
from scipy.stats import kendalltau
from pathlib import Path
import gzip,csv

def store(name,rows):
    pd.DataFrame(rows).to_csv(OUT/(name+'.csv'),index=False)
def jets_audit(ch):
    b,j,s=ch.group.b,ch.j,ch.s
    assert certify_motion(s,arc.sch,arc.b)['accepted']
    assert agrees(s,b.x)
    exact_jets(s)
    shifted,lo,n=continuous(b,j,b.x.offset)
    return dict(shift_ok=shifted,shift_min=np.min(lo))
def numerical(e):
    # Offline only. Complete continuous checks on the SAME B pool before rank diagnostics.
    rows=[]
    for g in e.groups:
        b=g.b
        q={n:rescore(b,n,e.res) for n in [8,16,48]}
        for j,status in enumerate(g.reason):
            ok=status=='passed'
            if status in ('screened','review_cap'):
                ok=continuous(b,j)[0]
                if ok:
                    try:assemble(b,j)
                    except ValueError:ok=False
            rows.append(dict(id=e.x.id,lane=g.lane,kind=g.kind[j],local=j,status=status,legal=ok,
                **{f'{key}{n}':q[n][key][j] for n in q for key in ('J','JF','JM','JFfull','JFcarry')},
                time=b.end[j],mean=q[16]['force_mean'][j]))
    return rows
def rank_stats(df):
    rows=[]
    for idx,g in df[df.legal].groupby('id',sort=False):
        val=g.J48.to_numpy()
        row=dict(id=idx,n=len(g))
        for name,a in [('gl8',g.J8),('gl16',g.J16),
            ('full',g.J16+(g.JFfull16-g.JF16)/200),
            ('carry',g.J16+(g.JFcarry16-g.JF16)/200),
            ('time',g.time),('mean',g['mean'])]:
            target=val if name.startswith('gl') else g.J16.to_numpy()
            k=a.to_numpy().argmin()
            row[name+'_regret']=target[k]-target.min()
            row[name+'_flip']=int(k!=target.argmin())
            row[name+'_tau']=kendalltau(target,a).statistic if len(a)>1 else np.nan
        rows.append(row)
    return rows
def main():
    hist,stress,archive=inputs()
    active=[];choices=[];num=[];match=[];ledger=[];edges=[];validation={}
    with gzip.open(OUT/'dense.csv.gz','wt',newline='') as f:
        writer=None
        for x in hist+stress:
            z=archive.get(x.id)
            for contract in (['A','B'] if z else ['B']):
                e=plan(x,contract,True)
                base=dict(id=x.id,phase=x.phase,group=x.group,contract=contract)
                ledger.extend([{**base,**v} for v in e.rows()])
                if e.packet:
                    ref,src,ep,digest=pickle.loads(e.packet)
                    assert digest==ref.digest==e.chosen.s.digest and ep==x.epoch
                    assert src==(x.source if e.chosen is e.inc else x.epoch)
                high=dense(x,contract,e.box,e.inc)
                records=high.rows()
                if records:
                    df=pd.DataFrame(records)
                    if writer is None:
                        columns=list(dict.fromkeys(['contract']+list(df.columns)))
                        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
                    writer.writerows(dict(r,contract=contract) for r in records)
                state={**base,**e.counts,'domain':e.why,'held_status':e.held_status,
                    'age':x.epoch-x.source if x.source is not None else np.nan,
                    'dense_attempts':len(records)}
                if e.box is not None:
                    state.update(dict(zip(('lo0','hi0','lo1','hi1'),e.box.ravel())))
                choices_now=dict(fixed=e.chosen,new=e.fresh,inc=e.inc,dense=high.chosen,dense_new=high.fresh)
                if z:
                    d=z['d'];old=Search(x,contract,True)
                    historical=old.old(z['s'],'dv4')
                    row=old.rows()[0]
                    choices_now['dv4']=historical
                    state.update(history_status=row['status'],history_digest=z['s'].digest,
                           matched=bool(historical and np.array_equal(z['s'].candidate.q_waypoint_rad,x.target)))
                    if contract=='A':
                        sel=d['selected'] or d.get('feasible_seed_repair') or {}
                        m=dict(id=x.id,time_s=x.epoch,request=d['request_id'],digest=z['s'].digest,
                            held_digest=None if not z['inc'] else z['inc'].digest,
                            family=sel.get('family','inc'),original_baseline_legal=d['baseline_feasible'],
                            status=row['status'],**{f'u{i}':v for i,v in enumerate(sel.get('u',[]))})
                        for k,name in [('J','J'),('JF','JF_pred'),('JM','JM_pred'),('a2','acceleration_squared'),
                             ('j2','jerk_squared'),('rem','task_integral'),('time','duration')]:
                            m['archive_'+k]=d['chosen'][name];m['error_'+k]=row[k]-d['chosen'][name]
                        match.append(m)
                        assert abs(m['error_J'])<1e-7,m
                else:state['matched']=False
                for role,ch in choices_now.items():
                    state[role]=ch.J if ch else np.nan
                    if ch:
                        key=x.id,ch.s.digest
                        if key not in validation:validation[key]=jets_audit(ch)
                        choices.append({**base,'role':role,**ch.row(),**validation[key]})
                active.append(state)
                if contract=='B':num.extend(numerical(e))
            if x.id in ('0','1','58','116') or (x.group=='D' and int(x.id)%10==0):
                print(x.id,len(ledger),len(num),len(validation),flush=True)
    store('states',active);store('choices',choices);store('parity',match)
    store('candidates',ledger);store('integration',num);store('ranks',rank_stats(pd.DataFrame(num)))
    print('validated unique choices',len(validation))
if __name__=='__main__':main()
