"""Initial stage check before promotion. Report raw overlap and true phase overlap separately."""
from records import *
for tag in sys.argv[1:]:
 assert read('checks/'+tag+'_continuity.json')['result']=='PASS'
 d=Data(tag)
 assert len(d.parts)<=5
 X=[];costs=[];out=[];sel=[]
 plans=read(d.raw/'planning.json')
 for a,h,t,b in d.parts:
    z=d.interval(a,b)[0];X.append(z)
    costs.append(float(np.trapezoid(norm(z[:,31:34]),dx=DT)))
    sel.append([(v['selected'],*part(v['choice'],'lane kind local')) for v in plans if z[0,0]<=v['source_s']<z[-1,0]])
 for j in range(1,len(X)):
    for i in sorted(set([0,1,j-2,j-1])):
        if i<0 or i>=j:continue
        n=min(len(X[i]),len(X[j]))
        f=X[j][:n]-X[i][:n]
        series=[]
        for p in range(3):
            def seq(num):
                a=d.parts[num]
                return X[num][20*(a[p]-a[0]):20*(a[p+1]-a[0])+1]
            x,y=seq(i),seq(j);stop=min(len(x),len(y));series.append(y[:stop]-x[:stop])
        delta=np.vstack(series)
        out.append(dict(earlier=i+1,later=j+1,overlap=n,dJF=costs[j]-costs[i],A_aligned_deg=abs(np.degrees(f[:,25:27])).max(),
           phase_deg=abs(np.degrees(delta[:,25:27])).max(),F_N=norm(delta[:,31:34]).max(),tau_Nm=np.max(abs(delta[:,7:13])),
           same_decisions=sel[i]==sel[j],T_q_deg=abs(np.degrees(X[i][-1,25:27]-X[j][-1,25:27])).max()))
        print(i+1,j+1,*list(out[-1].values())[3:])
 write("checks/"+tag+"_gate.json",dict(parts=d.parts,costs=costs,comparison=out))
