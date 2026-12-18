"""Independent analysis of complete/failed prefix trials."""
from evidence import source_for
from gridreport import *
import gridreport as gr
import hashlib
def digest(a):
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
def compare(tag,ref):
    p=source_for(tag)
    rows_=rows(p/'front.csv')
    raw=json.loads((p/'front.json').read_text())
    m=raw['m'];E=raw['epoch'];n=raw['n']
    base=np.load(Path('runs')/ref/'prefix.npz')
    phys=np.load(p/'front.npz')['data'] if (p/'front.npz').exists() else None
    t=np.load(p/'front_time.npy')
    validate=[]
    if phys is not None:
        assert len(phys)==n
        ids=np.maximum((np.arange(n)-m)//20+1,0)
        assert np.array_equal(ids,phys[:,1]) and np.all(np.diff(phys[:,0])>0)
        if raw['mode']!='science':
            assert np.array_equal(t[:,0],E+250000*np.arange(n))
            assert np.all(t[:,1]>=t[:,0])
        assert np.all(t[:,1]<=t[:,2])
        assert np.min(phys[:,2:7])>=0
        if (p/'prefix.npz').exists():
            actual=np.load(p/'prefix.npz')
            for k in ('id','steps','src','q','dq','tau','time','end'):
                a=actual[k];b=base[k]
                same_shape=a.shape==b.shape
                match=same_shape and np.array_equal(a,b)
                diff=None if not same_shape else float(np.max(np.abs(a-b)))
                validate.append(dict(case=tag,compare=ref,field=k,count=len(a),equal=match,max_diff=diff,
                                     sha256=digest(a),previous=digest(b)))
            assert np.array_equal(actual['tau'][ids],phys[:,7:13])
        for r in rows_:
            i=int(r['s'])
            if i:n0=i-1;assert t[n0,2]<=int(r['source_ns'])
            if r.get('ack_ns') and i+m<n:
                assert t[i+m,1]>=int(r['ack_ns'])>=int(r['available_ns'])
                if r.get('restore_ns'):
                    assert int(r['ack_ns'])>=int(r['installed_ns'])>=int(r['permitted_ns'])>=t[i+m-1,2]
                    j=int(r.get('stage_step') or (i+m-1))
                    assert i<j<i+m and t[j,1]>=int(r['restore_ns'])>=int(r['available_ns'])>=int(r['writer_ns'])>=t[j-1,2]
                else:assert int(r['available_ns'])>=t[i+m-1,2]
    data=[]
    for r in rows_:
        def g(k):
            if r.get(k):return int(r[k])
        if r.get('handoff_ns'):continue
        i=g('s');k=i//20
        v=dict(tag=tag,s=i,phase=r['stage'],has_issue=bool(r.get('error')),error=r.get('error',''))
        D=g('deadline');U=g('nominal')
        assert D==E+(i+m)*250000 and U==E+i*250000
        if raw['mode']!='science':assert g('source_ns')>=U
        for key,left,right in [('lag','nominal','start'),('sensor','start','after_ns'),('main','after_ns','ready_ns'),
            ('to_ready','start','ready_ns'),('thread','cpu','ready_cpu'),('integrate_wait','ready_ns','arrived_ns'),
            ('before_act','arrived_ns','writer_ns'),('load','writer_ns','available_ns'),('apply','available_ns','ack_ns'),
            ('to_load','start','available_ns'),('to_ack','start','ack_ns'),('end','start','end'),
            ('slack','available_ns','deadline'),('slack_ack','ack_ns','deadline'),('early','after_ns','dispatch_ns'),
            ('execution','dispatch_ns','ready_ns'),('front_veto','ack_ns','veto_ns')]:
            if g('restore_ns') and key in ('integrate_wait','before_act'):continue
            if g(left) and g(right):v[key]=(g(right)-g(left))*1.e-6
        a=t[i:i+20]
        if len(a)==20:
            v['physical']=np.sum(a[:,2]-a[:,1])*1.e-6
            v['native_end']=(a[-1,2]-U)*1.e-6
        if raw['mode']!='science':
            A=g('available_ns')
            v['legal_load']=False;v['old_ack']=bool(g('ack_ns') and g('ack_ns')<=D)
            v['by_grid']=bool(g('ready_ns') and g('ready_ns')<=D)
            if A:
                step=max(i+m,(A-E+249999)//250000)
                delay=E+step*250000-A
                assert step==g('target') and delay==g('quantization_ns')
                v.update(legal_load=bool(step==i+m and 0<=delay<=250000),missed=step-i-m,Q_us=delay/1000)
            v['whole']=bool(len(a)==20 and a[-1,2]<=U+5000000)
        data.append(v)
    write(out/(tag+'.csv'),data)
    for phase in dict.fromkeys(z['phase'] for z in data):
        a=[z for z in data if z['phase']==phase]
        for fld in dict.fromkeys(k for v in a for k in v if k not in ('tag','phase','s','error')):
            y=[v[fld] for v in a if fld in v]
            if isinstance(y[0],bool):runs(tag,phase+'_'+fld,y)
            else:stat(tag,phase+'_'+fld,y)
    print(tag,n,raw['error'],'matches',sum(v['equal'] for v in validate),len(validate))
    return validate
if __name__=='__main__':
    gr.summary=[];gr.counts=[]
    results=[]
    for tag in sys.argv[2:]:results.extend(compare(tag,sys.argv[1]))
    write(out/'proof.csv',results);write(out/'cost.csv',gr.summary);write(out/'counts.csv',gr.counts)
