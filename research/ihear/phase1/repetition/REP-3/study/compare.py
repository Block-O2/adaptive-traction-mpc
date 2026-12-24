"""Paired comparisons, failures, costs of prefixes, computation. Never impute an unexecuted tail."""
from common3 import *
from closed import profile
import pandas as pd
from collections import Counter
def tab(key):return pd.read_csv('tables/'+key+'.csv')
def frame(key,q):q.to_csv('tables/'+key+'.csv',index=False,encoding='utf-8-sig')
def run():
    tested=[x.name for x in sorted(Path('runs').iterdir()) if (x/'exit').exists()]
    ok=[];failed=[];index=[]
    for tag in tested:
        p=Path('runs')/tag
        status=read(p/'shutdown.json') if (p/'shutdown.json').exists() else {}
        check=Path('checks')/(tag+'_validated.json')
        code=(p/'exit').read_text().strip()
        entry=dict(tag=tag,rc=code,status=status.get('status'),path=p.as_posix(),raw='raw/'+tag,verified=check.exists(),
              host='logs/'+tag+'.host',configuration='logs/'+tag+'.json' if tag!='D0' else 'baseline',
              code=(p/'code').as_posix(),controller_sha=digest(p/'source.sha256') if (p/'source.sha256').exists() else None)
        if check.exists():
            assert status.get('status')=='COMPLETE' and code=='0'
            ok.append(tag)
            d=read(check)
            entry.update(**project(d,'physical repetitions wall_s peak_rss_kib disk_bytes'),segments=entry['path']+'/segments/index.json',
                first=entry['path']+'/front.npz',receipts=entry['path']+'/native/chunks/index.json',proof='checks/'+tag+'_continuity.json')
        else:
            fault=read(p/'fault.json') if (p/'fault.json').exists() else {}
            if status.get('status')=='COMPLETE' and code=='0':raise ValueError('needs audit '+tag)
            entry['error']=str(fault.get('error',status.get('first','see log')))
            entry['steps']=status.get('step')
            failed.append(entry)
        index.append(entry)
    save('raw_index',index);write('checks/sessions.json',index)
    if failed:save('failures',failed)
    def concat(k):return pd.concat([tab(tag+'_'+k) for tag in ok if Path('tables/'+tag+'_'+k+'.csv').exists()],ignore_index=True)
    for key in ['interface','attempts','timing','transitions','repetitions','costs']:
        frames=[]
        for tag in ok:
            if Path('tables/'+tag+'_'+key+'.csv').exists():
                v=tab(tag+'_'+key)
                v['tag']=tag
                frames.append(v)
        if frames:frame(key,pd.concat(frames,ignore_index=True))
    q=concat('detail')
    frame('phases',q)
    ref=q[q.tag=='D0'].set_index(['rep','phase'])
    d0=Data('D0')
    Dmax=len(d0.parts)
    archive=load_rep2()
    for j in range(Dmax+1,int(q.rep.max())+1):
        z,y,c=source(archive,j)
        for name,l,r in zip(['OUT','HOLD','RET','ALL'],[*c[:3],0],[*c[1:],c[3]]):
            result=profile(z[20*l:20*r+1],y[l:r+1],(r-l)*.005)
            ref.loc[(j,name),list(result)]=list(result.values())
    raw=[];windows=[];additional=[]
    metrics=['JF','JM','Favg','Mavg','Fmax','Mmax','jRMS','jMax','aRMS','vRMS','tracking','track_h','track_k',
             'ref_jRMS','surface_rms','patch_peak','tau_h_abs','tau_k_abs','abs_fr','ft','dF_RMS','gap_mobile','torque_use','dF_max']
    for tag in ok:
        session=Data(tag)
        for j in range(1,len(session.parts)+1):
            base=d0 if j<=Dmax else archive
            z,y,c=source(session,j);z0,y0,c0=source(base,j)
            phase_data=q[(q.tag==tag)&(q.rep==j)]
            assert c[2]-c[1]==c0[2]-c0[1],('HOLD clock changed',tag,j,c,c0)
            for _,v in phase_data.iterrows():
                b=ref.loc[(j,v.phase)]
                d={k:v[k] for k in ['tag','rep','phase','T',*metrics]}
                d.update(D_T=b['T'],dT_ms=(v['T']-b['T'])*1000,reference='D0' if j<=Dmax else 'REP2_R30')
                for k in metrics:
                    d['d'+k]=v[k]-b[k]
                    if abs(b[k])>1e-9:d['pct_'+k]=100*(v[k]/b[k]-1)
                for key,mean in [('JF','Favg'),('JM','Mavg')]:
                    d[key+'_load']=(v[mean]-b[mean])*b['T']
                    d[key+'_time']=(v['T']-b['T'])*v[mean]
                    assert abs(d[key+'_time']+d[key+'_load']-d['d'+key])<1e-8
                raw.append(d)
            for stage,L,H in [('OUT',0,1),('HOLD',1,2),('RET',2,3),('ALL',0,3)]:
                n=min(c[H]-c[L],c0[H]-c0[L])*20
                def native(x,l):
                    return wr_metrics(x[l*20:l*20+n+1,31:37],n*DT)
                a=native(z,c[L]);b0=native(z0,c0[L])
                windows.append(dict(tag=tag,rep=j,phase=stage,T=n*DT,**{'d'+k:a[k]-b0[k] for k in ['JF','JM','Favg','Mavg','Fmax','Mmax']},
                    **{'candidate_'+k:v for k,v in a.items()},**{'D_'+k:v for k,v in b0.items()}))
            if j==3 or tag.startswith('S'):
                measure={'tag':tag,'rep':j}
                for seg,key in [((0,c[1]),'OUT'),((c[1],c[2]),'HOLD'),((c[2],c[3]),'RET')]:
                    l,r=seg
                    w=z[20*l:20*r+1];q0=w[:,25:27];W=w[:,31:37]
                    f=m.patches(q0,W)
                    local=norm(f)
                    concentrations=local.max(1)/np.maximum(1e-10,local.mean(1))
                    for patch in range(16):
                        additional.append(dict(**measure,phase=key,patch=patch,axial=patch//4,around=patch%4,
                            maximum_local_force_n=local[:,patch].max(),rms_force_n=m.rms(local[:,patch]),
                            rms_concentration=m.rms(concentrations),peak_concentration=concentrations.max(),
                            peak_share=concentrations.max()/16))
    save('paired',raw);save('common_window',windows);save('surface',additional)
    d=pd.DataFrame(raw)
    ss=d[(d.rep==3)&(d.phase=='OUT')].copy()
    for k in [['JF','JM'],['Favg','Mavg','Fmax','Mmax','jRMS','tracking']]:
        ss['pareto_'+str(len(k))]=pareto(ss.to_dict('records'),k)
    r=tab('screen');r=r[r.clock=='fixed'].set_index('name')
    local=tab('local').set_index('name')
    both=pd.concat([r,local])
    interface=tab('interface')
    for i,v in ss.iterrows():
        k={'P0':'D0','EF':'MF','EK20':'MK20','D0Z':'D0','SK20':'MK20','SLB':'LB','SLC':'LC','SLE':'LE','SMK10':'MK10'}.get(v.tag,v.tag)
        if k not in both.index:continue
        a=both.loc[k]
        for field in ['JF','JM','Favg','Fmax','Mmax','jRMS']:
            ss.loc[i,'pred_pct_'+field]=a['pct_'+field] if field!='Favg' else a['pct_JF']
    ss=ss.merge(interface[interface.rep==3],how='left',on=['tag','rep'])
    frame('main',ss)
    score=[]
    for name in ['JF','JM','Favg','Fmax','Mmax','jRMS']:
        A1=ss[ss.tag.isin(['MK10','MK20','MK30','MK50','MK','MF','MH','MG','MT'])]
        if len(A1)<2:continue
        x=A1['pred_pct_'+name];y=A1['pct_'+name]
        score.append(dict(metric=name,n=len(x),same_sign=int((x*y>0).sum()),mae_percentage_point=abs(x-y).mean(),
                           rho=x.rank().corr(y.rank()),pearson=x.corr(y)))
    if score:save('prediction',score)
    print(ss[['tag','T','JF','JM','Favg','Fmax','Mmax','tracking','jRMS','dT_ms','selected','activated']].round(4).to_string(index=False))
    write('results/summary.json',json.loads(ss.to_json(orient='records',double_precision=13)))
if __name__=='__main__':run()
