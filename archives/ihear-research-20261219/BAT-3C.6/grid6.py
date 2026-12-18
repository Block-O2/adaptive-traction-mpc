"""Additional wall-clock stress test only. Keep the V2 request clock, add an external
periodic input release and separately score absolute readiness and accumulated delay."""
from final6 import *
import service6
class Grid(Upper):
    def poll(self,k,pace):
        if k==0:
            global epoch
            epoch=now()+20_000_000
        due=epoch+k*H
        j=self.job
        begin=now();work=0
        if j and j.plan is None:
            if receive(self.proc,j,max(0,(due-now())*1e-9)):
                qualify(j)
                work=now()-j.rx[0]
        study.rest_until(due)
        if j and j.b==k+1 and not j.plan:
            # Preserve a late diagnostic fixture. Charge this wait to start delay.
            if not receive(self.proc,j,5.):raise TimeoutError('WORKER')
            qualify(j);work=now()-j.rx[0]
        return j if j and j.b==k+1 else None,now()-begin,work
if __name__=='__main__':
    service6.Upper=Grid
    tag=sys.argv[1]
    run(tag,[5],N,int(sys.argv[2]),pace=True,postpone='defer' in sys.argv,warm=1)
    save(Path('raw')/tag/'external.json',dict(epoch_ns=epoch,period=H))
    print('periodic',tag,epoch)
