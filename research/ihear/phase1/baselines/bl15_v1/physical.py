"""One independent RT2 parent per process. Jobs are frozen before dispatch."""
from expanded import P,admit
import os,sys,time,json,copy,subprocess,math
from pathlib import Path
import simulate as s
from choices import action
from common import read,sha
import branch
L=P.parent/'bl1_v1'
B=P.parent/'bl0_v1'

def settings(h):
    if h in ['D0','D1','D2']:
        return s.config(h,'development')
    if h not in ('N0','N1','N2'):raise ValueError('split violation')
    subprocess.run(['sha256sum','--quiet','-c','protocol/validation.sha256'],check=True,cwd=P)
    args=s.c.settings(0,'dev',0)
    case=args['qualification_case']
    height,mass,k,d,t,b,f,x,z=read(P/'protocol/new.json')[h]
    case.update(case_key='bl15_'+h,evidence_category='bl15_frozen_validation')
    case['physical'].update(height_m=height,body_mass_kg=mass,
        passive_stiffness_nm_rad=[k,k],passive_damping_nms_rad=[d,d],
        thigh_length_scale=t,shank_length_scale=b,cuff_fraction_of_shank=f,hip_translation_xz_m=[x,z])
    return args

def choose(code,obs):
    if isinstance(code,str):
        if code=='timeout':time.sleep(.20)
        if code=='exception':raise ValueError('injected callback')
        return action(code,obs)
    if 'rule' in code:
        # A causal phase-progress feedback table. No case id or future samples.
        axis=code['axis']
        prog=(math.degrees(obs['estimated_q_dq'][axis])-[5,10][axis])/[115,110][axis]
        return choose(code['hi' if prog>=code['cut'] else 'lo'],obs)
    p=dict(kind='expanded',scale=[1,1],extra=0)
    p.update(code)
    if 'pick' in p:p['pick']=obs['phase'].lower()+'_dq_'+p['pick']
    return p

class Panel(s.Panel):
    def __init__(self,job):
        super().__init__(job)
        self.book=job.get('plans',{})
    def route(self,key,obs):
        if key!='B':self.plan=self.book.get(key,{self.site:key})
        row=self.events[-1]
        row['commit']=self.plan
        code=self.plan.get(self.site,'B')
        row['decision']=dict(code=code)
        return choose(code,obs)

if __name__=='__main__':
    queue,name=sys.argv[1:]
    job=read(Path(queue))[name]
    h=job['human']
    args=settings(h)
    s.P=P
    s.Panel=Panel
    s.config=lambda person,split:args
    s.branch.admission=admit
    s.run(queue,name)
