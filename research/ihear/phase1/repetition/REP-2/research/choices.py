"""Compare true online requests in source order, split by phase. IDs are never re-used."""
from records import *
from collections import Counter
from itertools import combinations,groupby
scales=['u0','u1','t0','t1']
def compact(d):
    # Keep a reduced per-solve representation, then release the full planner input.
    data=read(d.raw/'planning.json')
    calls={};phase_index=Counter()
    for idx,q in enumerate(data):
        source=round((q['source_s']-10.24)*200)
        j=next(j for j,(a,h,t,b) in enumerate(d.parts,1) if a<=source<b)
        ph=q['phase'];key=(j,ph);pos=phase_index[key];phase_index[key]+=1
        a,h,t,b=d.parts[j-1]
        start={'OUTBOUND':a,'HOLD':h,'RETURN':t}[ph]
        r=q['choice'];assert int(r['id'])==idx
        meta=dict(rep=j,phase=ph,ordinal=pos,request=q['request_id'],source_k=source,phase_k=source-start,local_k=source-a,
             selected=q['selected'],digest=q['digest'],**project(r,'local lane kind u0 u1 t0 t1 J JF JM'),duration_s=q['duration_s'])
        obs=q['input']['obs']
        for z,unit in enumerate(('rad','rad_s','rad_s2')):
            for c in range(2):meta['obs%d_'%c+unit]=obs[z][c]
        calls[idx]=(j,(ph,pos),meta)
    del data
    active={int(v['idx']):int(v['k']) for v in d.plans}
    for idx,sc in enumerate(stream_lines(d.raw/'schedules.jsonl.gz')):
        assert int(sc['id'])==idx and sc['digest']==calls[idx][-1]['digest']
    assert idx+1==len(calls)
    ret={j:{} for j in range(1,len(d.parts)+1)}
    for idx,(key,block) in enumerate(groupby(stream_lines(d.raw/'candidates.jsonl.gz'),key=lambda v:v['id'])):
        assert int(key)==idx
        j,slot,meta=calls[idx];ranks=Counter();stats={}
        for v in block:
            g=part(v,'lane kind');pos=ranks[g];ranks[g]+=1
            stats[g+(pos,)]=part(v,'status audit u0 u1 t0 t1')
        meta.update(candidates=len(stats),activated_at=active.get(meta['request']))
        ret[j][slot]=(meta,stats)
    assert idx+1==len(calls)
    save(d.tag+'_requests',[x[-1] for x in calls.values()])
    return ret

def compare(i,j,a,b):
    row=dict(earlier=i,later=j,paired=0,unpaired_calls=len(a.keys()^b.keys()),
        candidates_left=sum(len(x[1]) for x in a.values()),candidates_right=sum(len(x[1]) for x in b.values()),
        unpaired_candidates=0,status_or_audit_changed=0,candidate_numeric_changed=0,candidate_null_changed=0,
        selection_changed=0,new_inc_changed=0,choice_numeric_changed=0,digest_changed=0,
        first_selection_k=None,first_digest_k=None,first_pool_k=None,first_numeric_k=None,
        relative_source_changed=0,positive_activation_changed=0)
    pool=[];vals=[];details=[];available=np.zeros(4,int);first_param=[None]*4
    cols=['u0','u1','t0','t1','duration_s','J','JF','JM']+['obs%d_'%c+u for u in ('rad','rad_s','rad_s2') for c in range(2)]
    for key,(x,ca) in a.items():
        if key not in b:continue
        y,cb=b[key]
        row['paired']+=1
        common=ca.keys()&cb.keys()
        extra=len(ca)+len(cb)-2*len(common)
        disc=part(x,'selected lane kind local')!=part(y,'selected lane kind local')
        digest_changed=x['digest']!=y['digest']
        row['relative_source_changed']+=x['phase_k']!=y['phase_k']
        row['positive_activation_changed']+=(x['activated_at'] is None)!=(y['activated_at'] is None)
        row['selection_changed']+=disc;row['new_inc_changed']+=x['selected']!=y['selected']
        row['choice_numeric_changed']+=part(x,'u0 u1 t0 t1')!=part(y,'u0 u1 t0 t1')
        row['digest_changed']+=digest_changed
        delta=[abs(x[k]-y[k]) if x[k]!=None and y[k]!=None else np.nan for k in cols]
        vals.append(delta)
        status=changed=null=0
        for k in common:
            v=ca[k];w=cb[k];status+=v[:2]!=w[:2]
            for ix in range(4):
                if v[ix+2]!=None and w[ix+2]!=None:
                    available[ix]+=1
                    if first_param[ix] is None and v[ix+2]!=w[ix+2]:first_param[ix]=x['local_k']
            if v[2:]==w[2:]:continue
            changed+=1
            if any((l is None)!=(r is None) for l,r in zip(v[2:],w[2:])):null+=1
            pool.append([abs(l-r) if l!=None and r!=None else 0 for l,r in zip(v[2:],w[2:])])
        row['unpaired_candidates']+=extra;row['status_or_audit_changed']+=status
        row['candidate_numeric_changed']+=changed;row['candidate_null_changed']+=null
        for k,flag in [('selection',disc),('digest',digest_changed),('pool',status or changed or extra),('numeric',np.nansum(delta[:5]))]:
            if flag and row['first_'+k+'_k'] is None:row['first_'+k+'_k']=x['local_k']
        details.append(dict(earlier=i,later=j,phase=x['phase'],ordinal=x['ordinal'],source_left=x['source_k'],source_right=y['source_k'],
            left_req=x['request'],right_req=y['request'],local_k=x['local_k'],left_normal=x['selected'],right_normal=y['selected'],
            different_decision=disc,different_digest=digest_changed,unmatched=extra,changed_status=status,changed_coefficients=changed,
            **{'abs_'+k:v if np.isfinite(v) else '' for k,v in zip(cols,delta)}))
    for index,k in enumerate(scales):
        y=np.array([x[index] for x in pool])
        s='candidate_'+k
        row[s+'_paired']=available[index];row[s+'_first_k']=first_param[index]
        row[s+'_max']=np.max(y,initial=0.);row[s+'_absolute_sum']=y.sum()
        row[s+'_rms']=np.sqrt(np.sum(y*y)/available[index]) if available[index] else None
    for k,x in zip(cols,np.asarray(vals).T):
        z=x[np.isfinite(x)]
        if len(z):row[k+'_max']=z.max();row[k+'_rms']=rms(z);row[k+'_absolute_sum']=z.sum()
    return row,details
def main(tag):
    d=Data(tag);n=len(d.parts);X=compact(d)
    result=[];detail=[]
    for i,j in combinations(X,2):
        if i not in (1,2,j-1,j-2) and j!=n:continue
        row,det=compare(i,j,X[i],X[j]);result.append(row)
        if (i,j) in ((1,2),(2,3),(2,5),(2,10),(2,30),(29,30)):detail.extend(det)
    save(tag+'_plan_pairs',result);save(tag+'_plan_calls',detail)
    print(tag,len(result),'compared')
if __name__=='__main__':
    for name in sys.argv[1:]:main(name)
