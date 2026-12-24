"""The complete policy input is a causal preview, request count and a frozen plan."""
import math
def suggest(plan,site,o):
    if isinstance(plan,dict):code=plan.get(site,'B')
    elif plan.startswith('seq'):
        from sequence import decide
        code,info=decide(plan,site,o)
        return action(code,o),dict(code=code,detail=info)
    else:code=plan # single
    return action(code,o),dict(code=code)

def action(code,o):
    if code=='B':return dict(kind='B')
    if code.startswith('n'):
        return dict(kind='select',label=o['phase'].lower()+'_dq_'+code[1:])
    s=1 if o['phase']=='OUTBOUND' else -1
    moves={'M':[-1.15,1.10],'P':[1.15,-1.10],'M2':[-2.30,2.20],'P2':[2.30,-2.20],
           'K':[0.,-.3],'A':[1.15*s,1.10*s],'Z':[-1.15*s,-1.10*s],
           'limit':[2.5,2.5],'small':[-.575,.55]}
    return dict(kind='position',deg=moves[code])

