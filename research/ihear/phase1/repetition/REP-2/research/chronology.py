"""Additional evidence from independent runs and the original REP-1 tables."""
from records import *
from collections import Counter
def clock(d):
    seen=d.get('continuity')
    assert [v['phase'] for v in d.cfg['phase_limits']]==['COMMISSIONING','ACTIVE_RECOVERY','TASK']+['INTER_REPETITION','TASK']*(len(d.parts)-1)
    assert all(v['measurements']==v['history']==v['parent']+1==P+v['k']+1 for v in seen)
    assert all(v['response']>=4 for v in seen)
    assert [x['k'] for x in seen if x['event']=='ENTRY']==[a for a,h,t,b in d.parts]
    assert [x['k'] for x in seen if x['event']=='COMPLETE']==[b for a,h,t,b in d.parts]
    out=[];hand=[]
    for i,(a,h,t,b) in enumerate(d.parts,1):
        r=d.done[i-1];s=d.anchors_for(i)
        evidence=d.get('phase_%02d'%i)['dwell'];assert len(evidence)==t-h
        series=np.cumsum([x['credited_s'] for x in evidence])
        out.append(dict(rep=i,source_A=a,first_HOLD=h,first_RETURN=t,source_T=b,
            A_s=s['A']['time_s'],M_s=s['M']['time_s'],T_s=s['T']['time_s'],HOLD_ms=5*(t-h),
            credited_s=series[-1],credited_101_s=series[100],minus_half_ps=(series[100]-.5)*1e12,
            at_101_s=evidence[100]['sample_time_s'],previous_credit_s=series[-2],all_valid=all(v['valid'] for v in evidence),
            task_elapsed_s=r['commit']['actual_task_elapsed_s'],A_float_minus_grid_s=s['A']['time_s']-(S+a*20)*DT,
            T_float_minus_grid_s=s['T']['time_s']-(S+b*20)*DT,
            T_owner=r['owner'],T_ack=r['parent'],ver=3*(i-1)+2))
        if i==1:continue
        prev=d.done[i-2];k=prev['k'];m=s['M']['k']
        z,q,tr,e,_=d.interval(k,m)
        live=list(d.lists('command_receipts',P+k,P+m+1))
        move=next(v for v in d.plans if int(v['source'])>=a and v['kind']!='rest')
        assert int(move['source'])<int(move['k'])<m and move['idx']==str(live[-1]['lease_id'])
        for optional,step in [('T',k),('next_sample',k+1),('B',prev['B']),('A',a),('motion_request',int(move['source'])),
                              ('takeover',int(move['k'])),('changed_source',m-1),('M',m)]:
            rec=live[step-k];beg=S+step*20
            assert rec['native_steps']==20
            hand.append(dict(before=i-1,after=i,event=optional,k=step,node=beg,physics_s=tr[step-k]['time_s'],
                offset_ms=(step-k)*5,command=rec['receipt_index'],phase=rec.get('task_phase'),lease=rec.get('lease_id'),
                source_step=rec['source_step'],ack_ns=rec['ack_ns'],capture_ns=tr[step-k]['capture'],
                commit_ns=prev['committed_ns'],first_positive_step=beg+1,request=move['idx'],issue=move['issue']))
    save(d.tag+'_clock',out);save(d.tag+'_handover_events',hand)
def prefix(d,small):
    n=small.parts[-1][-1]
    digestor=hashlib.sha256(np.load(d.p/'front.npz')['data'].tobytes())
    for v in d.blocks:
        if v['k']>=n:break
        with open(d.p/'segments'/v['file'],'rb') as f:a=pickle.load(f)
        digestor.update(a['x'][:20*(n-v['k']),:37].tobytes())
    result=read('checks/'+small.tag+'_continuity.json')
    assert digestor.hexdigest()==result['physics37_sha256']
    return {**project(result,'tag steps task physics37_sha256'),'through':small.parts[-1][-1]}
def legacy():
    fields=[]
    for r in rows(FROZEN/'tables/repetitions03.csv'):
        tag=r['tag'][0]+'01'
        s=rows('tables/'+tag+'_repetitions.csv')[int(r['rep'])-1]
        for k in r:
            if k=='tag':continue
            assert s[k]==r[k],(tag,k,r[k],s[k])
        fields.append(dict(original=r['tag'],rep=r['rep'],rep2=tag,same_fields=len(r)-1,JF=s['JF_Ns'],JM=s['JM_Nms']))
    save('regression_metrics',fields)
    write('checks/independent_prefix.json',[prefix(Data('R30'),Data(x)) for x in ('A01','B01','R03','R05')])
if __name__=='__main__':
    for tag in sys.argv[1:]:
        if tag=='legacy':legacy()
        else:clock(Data(tag))
