"""Causal replay & supplemental translation veto after session shutdown."""
import sys
from pathlib import Path
import numpy as np
from identifier import Identifier
from offset_check import TranslationCheck
from qp import Config
import csv,json
out=[]
for root in sorted(Path('runs').glob('full_P*')):
    z=np.load(root/'shadow/stream.npz')
    c=Identifier(Config())
    extra=TranslationCheck(Config())
    for a,ref in zip(z['samples'],z['active']):
        u=c.step(a[1],a[3:21],a[21:])
        np.testing.assert_array_equal(np.r_[u.fit,u.H,u.beta,u.z],ref)
        extra.step(a[1],a[3:21],a[21:])
    assert not c.errors and not extra.errors
    v=lambda ident:[d['decision'] for d in ident.events if d['reason']=='accept']
    assert v(c)==[x[0] for x in json.loads((root/'shadow/events.json').read_bytes())['versions'][1:]]
    out.append(dict(run=root.name,frames=len(z['samples']),replay_equal=True,accepted=len(v(c)),
        translation_accept=len(v(extra)),translation_veto=sum(d['reason']=='translation' for d in extra.events),
        same_frames=v(c)==v(extra)))
    print(out[-1])
with open('tables/replay.csv','w',encoding='utf-8-sig',newline='') as f:
    d=csv.DictWriter(f,fieldnames=out[0]);d.writeheader();d.writerows(out)
