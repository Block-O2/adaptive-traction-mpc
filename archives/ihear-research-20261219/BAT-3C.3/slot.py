"""One event loop. No plant object, motor write API, or production approval state."""
from dataclasses import dataclass
import math
from threading import get_ident
T=5_000_000
@dataclass(frozen=True,slots=True)
class Owner:
    request:int
    phase:str
    digest:str
    model:str
    begin:int
    end:int
    review:int
    origin:int
@dataclass(frozen=True,slots=True)
class Source:
    step:int
    parent:int
    owner:Owner
    stamp:int
    published:int
    target_ns:int
    jet:tuple
    actual:tuple
@dataclass(frozen=True,slots=True)
class Proposal:
    src:Source
    step:int
    parent:int
    tau:tuple
    ready:int
    safe:bool
@dataclass(frozen=True,slots=True)
class Receipt:
    src:Source
    branch:str
    step:int
    parent:int
    tau:tuple
    token:object
def torque(y):
    return len(y)==6 and all(math.isfinite(z) and abs(z)<=k for z,k in zip(y,(436,436,194,102,66,66)))
class Slot:
    # Local integer stamps in ns. Authoritative approvals are deliberately impossible.
    def __init__(self):
        self.writer=get_ident();self.state='EMPTY';self.stop=False;self.last=None
        self.pending=None;self.ticket=None;self.water=-1
    def own(self):
        if self.writer!=get_ident():raise PermissionError('WRITER')
    def publish(self,s):
        self.own()
        if self.state not in ('EMPTY','CONSUMED'):raise ValueError('OCCUPIED_OR_LATCHED')
        if self.last and (s.step!=self.last.step or s.parent!=self.last.parent+1 or
                s.actual!=self.last.tau or s.target_ns!=self.last.src.target_ns+T):
            self.state='FAULT';raise ValueError('PREDECESSOR')
        self.src=s;self.state='OPEN';self.water=s.step
        self.ticket=self.pending=None
    def put(self,p):
        self.own()
        if self.state!='OPEN' or self.pending is not None:raise ValueError('SECOND_PENDING')
        self.pending=p
    def revoke(self,hard=True):
        self.own()
        if hard or self.state in ('ISSUED','CONFIRMED'):self.state='FAULT'
        else:self.stop=True
    def monitor(self,step,ok):
        self.own()
        if step!=self.water+1 or step>self.src.step+20 or not ok:self.revoke()
        else:self.water=step
    def review(self,owner,stop,at,*,evidence=False):
        self.own()
        if self.state!='OPEN':raise ValueError('STATE')
        s=self.src;p=self.pending;b=s.target_ns
        if s.published<s.stamp or s.published>at or not b-500_000<=at<=b-200_000 or not torque(s.actual) or not 0<=b-s.stamp<=T:
            self.state='FAULT';return 'INVALID_OR_LATE'
        if not stop or stop.src is not s or not stop.safe or stop.ready>b-1_400_000 or stop.ready>at or stop.ready<s.published or stop.step!=s.step+20 or stop.parent!=s.parent or not (torque(stop.tau) or (evidence and stop.tau==())):
            self.state='FAULT';return 'NO_RESERVE'
        # No external proof of the hidden suffix or emergency branch exists.
        # evidence=True is a labelled fixture for state-machine tests only.
        if not evidence:self.state='FAULT';return 'UNPROVEN'
        ok=(not self.stop and p is not None and p.src is s and p.step==s.step+20 and p.parent==s.parent and
            s.published<=p.ready<=min(at,b-500_000) and p.safe and torque(p.tau) and
            owner is s.owner and owner.begin<=s.step and s.step+40<=owner.end and
            0<=owner.origin<=owner.review<=s.stamp and b+T-min(owner.origin,owner.review,s.stamp)<=100_000_000)
        self.selected=p if ok else stop
        self.choice='TRACK' if ok else 'STOP'
        self.state='REVIEWED'
        return self.choice
    def select(self,owner,now):
        self.own()
        if self.state!='REVIEWED':return None
        s=self.src
        if not (s.target_ns-200_000<=now<s.target_ns-20_000) or (self.choice=='TRACK' and (owner is not s.owner or self.stop)):
            self.state='FAULT';return None
        if self.choice=='STOP':self.stop=True
        self.ticket=Receipt(s,self.choice,s.step+20,s.parent,self.selected.tau,object())
        self.issue=now
        self.state='ISSUED'
        return self.ticket
    def ack(self,r,at):
        self.own()
        if self.state!='ISSUED' or r is not self.ticket or not self.issue<=at<=self.src.target_ns-20_000:
            self.state='UNKNOWN';return False
        self.state='CONFIRMED';return True
    def consume(self,step,owner):
        self.own()
        if self.state!='CONFIRMED' or step!=self.ticket.step or (self.choice=='TRACK' and owner is not self.src.owner):
            self.state='FAULT';return False
        self.state='CONSUMED';self.last=self.ticket
        return True
