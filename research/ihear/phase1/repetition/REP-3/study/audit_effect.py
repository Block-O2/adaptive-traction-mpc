"""Quantify nominal-control equality, within-phase transfer, lost command and later recovery."""
from common3 import *
from collections import Counter
from itertools import chain
import pandas as pd
def hash_prefix(d,n):
    total=d.parts[n-1][-1]*20
    hasher=hashlib.sha256(np.load(d.p/'front.npz')['data'].tobytes())
    for b in d.blocks:
        if b['first']>=total:break
        with (d.p/'segments'/b['file']).open('rb') as fp:
            x=pickle.load(fp)['x']
        hasher.update(x[:total-b['first'],:37].tobytes())
    return hasher.hexdigest()
def zero_test():
    d,z=Data('D0'),Data('D0Z')
    n=z.parts[-1][-1];assert n==d.parts[3][-1]
    sha0=hash_prefix(d,4);shaz=hash_prefix(z,4)
    assert sha0==shaz==read('checks/D0Z_continuity.json')['physics37_sha256']
    prop='k source idx phase kind origin digest source_s fork_s'
    assert [part(i,prop) for i in d.plans if int(i['k'])<n]==[part(i,prop) for i in z.plans]
    fields='receipt_index parent command_torque_nm validation_reference_q_rad validation_reference_dq_rad_s lease_sha lease_id model_version'
    count=0
    for x,y in zip(d.lists('command_receipts',P,P+n),z.lists('command_receipts',P,P+n),strict=True):
        assert part(x,fields)==part(y,fields)
        count+=1
    assert count==n
    comp={}
    for key in ['candidates','schedules']:
        lines=stream_lines(d.raw/(key+'.jsonl.gz'))
        i=0
        for r in stream_lines(z.raw/(key+'.jsonl.gz')):
            assert r==next(lines);i+=1
        comp[key]=i
    write('checks/zero.json',dict(status='PASS',N=4,sha256=sha0,native_steps=S+20*n,
        command_count=count,plans=len(z.plans),matched_plan_fields=prop,matched_command_fields=fields,**comp))
def process():
    effects=[];bench=[];recovery=[];window=[];rejections=[];arr=[]
    for entry in read('checks/sessions.json'):
        if not entry['verified']:continue
        tag=entry['tag'];d=Data(tag)
        config=read('logs/'+tag+'.json') if tag!='D0' else {'last':0}
        for j in range(3,len(d.parts)+1):
            a,h,t,b=d.parts[j-1]
            dom=Data('D0') if j<=6 else load_rep2()
            x0,r0,c0=source(dom,j);x,r,c=source(d,j)
            s=np.arange(len(x))*DT
            tw=(h-a)*.005
            d0cut=c0[1]*20
            # Time-normalized L2 distances are diagnostics. Raw costs are never normalized in this step.
            def align(mat,n):
                return np.stack([np.interp(np.linspace(0,1,n),np.linspace(0,1,len(mat)),v) for v in mat.T],1)
            for key,left,right,prev,nxt in zip(['OUT','HOLD','RET','ALL'],[*c[:3],0],[*c[1:],c[3]],[*c0[:3],0],[*c0[1:],c0[3]]):
                u=x[20*left:20*right+1];v=x0[20*prev:20*nxt+1]
                delta=align(u[:,25:37],len(v))-v[:,25:37]
                ref=align(r[left:right+1,:2],nxt-prev+1)-r0[prev:nxt+1,:2]
                recovery.append(dict(tag=tag,rep=j,phase=key,armed=3<=j<=config['last'],T_delta_ms=5*((right-left)-(nxt-prev)),
                    q_pk=np.rad2deg(abs(delta[:,:2]).max()),q_RMS=np.rad2deg(m.rms(norm(delta[:,:2]))),
                    ref_pk=np.rad2deg(abs(ref).max()),F_vector_RMS=m.rms(norm(delta[:,6:9])),
                    M_vector_RMS=m.rms(norm(delta[:,9:])),q_end_pk=np.degrees(abs(delta[-1,:2]).max()),
                    v_end_pk=np.degrees(abs(delta[-1,2:4]).max()),F_end_pk=abs(delta[-1,6:9]).max()))
            if j==3:
                for lo,hi in [(0,1.5),(1.5,2.1),(2.1,3.5),(3.5,5.),(5.,min(tw,d0cut*DT))]:
                    st,stop=round(lo/DT),round(hi/DT)
                    y=x[st:stop+1];z=x0[st:stop+1]
                    w=wr_metrics(y[:,31:],hi-lo);b0=wr_metrics(z[:,31:],hi-lo)
                    window.append(dict(tag=tag,start=lo,end=hi,**{'d'+k:w[k]-b0[k] for k in ('JF','JM','Fmax','Mmax')},
                        dFt=intg(m.tangent(y[:,25:27],y[:,31:])-m.tangent(z[:,25:27],z[:,31:]),hi-lo),
                        dFr=intg(abs(m.radial(y[:,25:27],y[:,31:]))-abs(m.radial(z[:,25:27],z[:,31:])),hi-lo)))
            if not 3<=j<=config['last']:continue
            source3=np.load(d.raw/f'source{j}.npz')
            target=source3['target']
            for i in range(0,min(h-a,len(target)-1),10):
                base=target[i,:2]-r0[i,:2]
                actual=r[i,:2]-r0[i,:2]
                effects.append(dict(tag=tag,rep=j,k=i,s=i*.005,request_h=np.degrees(base[0]),request_k=np.degrees(base[1]),
                    ref_h=np.degrees(actual[0]),ref_k=np.degrees(actual[1]),physical_h=np.degrees(x[i*20,25]-x0[i*20,25]),
                    physical_k=np.degrees(x[i*20,26]-x0[i*20,26])))
        attempts=[v for v in read(d.raw/'planning.json') if v.get('rep3',{}).get('state')=='rejected']
        for r in attempts:
            rejections.append(dict(tag=tag,**project(r,'request_id selected source_s'),D_lane=r['choice']['lane'],**r['rep3']))
        cfg=d.get('rep_config')
        res=read('checks/'+tag+'_resources.json')
        proof=read('checks/'+tag+'_continuity.json')
        data=pd.read_csv('tables/'+tag+'_detail.csv')
        out=data[(data.phase=='OUT')&(data.rep==3)].iloc[0]
        clocks=pd.read_csv(d.p/'plans.csv');a,h,_,_=d.parts[2]
        ready=clocks[(clocks.k>=a)&(clocks.k<h)]
        bench.append(dict(tag=tag,N=len(d.parts),**project(res,'wall_s physical_s task_wall_s post_s peak_rss_kib worker_peak_kib free_min_kib disk_bytes'),
            **project(proof,'steps physical_s max_age_ms closed active_plans identity_snapshots'.replace('physical_s ','')),
            **{k:out[k] for k in ['planner_mean','planner_p95','planner_max','control_mean','control_p95','control_max','control_over_5ms','wait_frames']},
            ready_p95=ready.ready_ms.quantile(.95),ready_max=ready.ready_ms.max(),above_cut=(ready.ready_ms>ready.cut_ms).sum(),
            deferrals=len(Path('logs/'+tag+'.deferred').read_text().splitlines()) if Path('logs/'+tag+'.deferred').exists() else 0))
    save('recovery',recovery);save('effects',effects);save('physical_windows',window)
    save('rejected',rejections);save('runtime',bench)
if __name__=='__main__':zero_test();process()
