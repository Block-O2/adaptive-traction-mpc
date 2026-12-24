"""Compare E1, E2 and independent sessions. Counts of labels can overstate changes."""
from common3 import *
def run():
    available={v['tag'] for v in read('checks/sessions.json') if v['verified']}
    rows0=[];detail=[]
    for name,ref in [('EF','MF'),('EK20','MK20'),('P0','D0'),('SK20','MK20'),('D0Z','D0'),('SLE','LE'),('SLC','LC'),('SLB','LB')]:
        if {name,ref}-available:continue
        da=Data(name);db=Data(ref)
        xa,ya,u=source(da,3);xb,yb,v=source(db,3)
        def acts(d):
            a,h,t,b=d.parts[2]
            acc={int(r['idx']):int(r['k']) for r in d.plans if a<=int(r['k'])<h}
            return {acc[r['request_id']]-a:r for r in read(d.raw/'planning.json') if r['request_id'] in acc and r.get('choice')}
        pa,pb=acts(da),acts(db)
        N=20*min(u[1],v[1])
        diff=ya[:N//20+1]-yb[:N//20+1]
        state=xa[:N+1]-xb[:N+1]
        ff=wr_metrics(xa[:20*u[1]+1,31:37],u[1]*.005)
        bb=wr_metrics(xb[:20*v[1]+1,31:37],v[1]*.005)
        shared=sorted(set(pa)&set(pb))
        mismatches=0;same=0;identical=0
        for k in shared:
            A,B=pa[k],pb[k]
            left=A['choice']['lane'];right=B['choice']['lane']
            samehash=A['digest']==B['digest']
            identical+=int(samehash)
            ix=diff[k:k+10]
            sameprefix=not np.any(ix)
            mismatches+=int(left!=right)
            same+=int(left!=right and sameprefix)
            detail.append(dict(A=name,B=ref,k=k,laneA=left,laneB=right,same_hash=samehash,
                same_effective_prefix=sameprefix,max_q_deg=np.degrees(abs(ix[:,:2]).max())))
        rows0.append(dict(A=name,B=ref,common_accepted=len(shared),hash_agreement=identical,different_lane=mismatches,
            same_prefix_different_lane=same,r3_equal=bool(xa.tobytes()==xb.tobytes() and ya.tobytes()==yb.tobytes()),
            end_difference_ms=5*(u[1]-v[1]),max_ref_deg=np.degrees(abs(diff[:,:2]).max()),
            max_q_deg=np.degrees(abs(state[:,25:27]).max()),max_dforce_N=norm(state[:,31:34]).max(),
            dJF=ff['JF']-bb['JF'],dJM=ff['JM']-bb['JM']))
    save('source_pairs',rows0);save('source_prefix',detail)
if __name__=='__main__':run()
