"""Pure causal decisions. No run name, patient identity, hidden config or future observation."""
from math import degrees, hypot, dist
FIXED={
    'seqResidual':{'O1':'M2','R1':'P'},
    'seqMix':{'O1':'M2','R1':'n09'},
    'seqTable':{'O3':'M','R1':'n09','R4':'M'},
    'seqReturn':{'R1':'n09','R4':'M'},
    'seqLate':{'O5':'M','R1':'n09','R5':'M'},
}
ROLL={
    'seqRoll':['R1','R2','R3'],
    'seqState':['O3','R1','R4'],
    'seqShift':['O5','R1','R5'],
}

def features(o):
    q=o['estimated_q_dq']
    ref=o['request_q_dq']
    # Fixed units: 1 degree, 5 deg/s, 1 degree error, 10 degrees, 10 N, 5 Nm.
    return ([degrees(x) for x in q[:2]]+[degrees(x)/5 for x in q[2:]]
          +[degrees(q[i]-ref[i]) for i in (0,1)]+[degrees(x)/10 for x in o['previous_delta']]
          +[hypot(*o['force'])/10,hypot(*o['moment'])/5])

def choose(site,o,examples):
    x=features(o)
    dd=[dist(x,v['x']) for v in examples]
    index=min(range(len(dd)),key=dd.__getitem__)
    est=examples[index]['effect']
    valid={k for k in est if not k.startswith('n') or any(
        e['label']==o['phase'].lower()+'_dq_'+k[1:] and e['feasible'] for e in o['candidates'])}
    code=min(valid,key=lambda c:(est[c],c!='B',c))
    return code,dict(x=x,distance=dd[index],predicted_dJF=est,available=sorted(valid))

def decide(plan,site,o):
    if plan in FIXED:return FIXED[plan].get(site,'B'),None
    if site not in ROLL[plan]:return 'B',None
    from prototypes import EXAMPLES
    return choose(site,o,EXAMPLES[site])

