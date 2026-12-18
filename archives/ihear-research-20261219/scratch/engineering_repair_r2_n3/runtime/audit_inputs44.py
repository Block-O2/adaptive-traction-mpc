"""Hash the frozen inputs and cross-check historical request/positive-step evidence."""
import os,json,hashlib,gzip
from pathlib import Path
root=Path(__file__).resolve().parent
d=Path(os.environ['P43_DATA'])
prior=d.parent/'single_layer_force_mpc_v01_pilot4_3'
old=root.parent/'single_layer_force_mpc_v01_pilot4_3'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(4<<20),b''):h.update(block)
    return h.hexdigest()
ident=read(root.parent/'single_layer_force_mpc_v01_pilot4_1/identity41.json')
for name,digest in ident['verified_live_files'].items():
    assert sha(Path('/home/research/coding')/name)==digest,name
control={**ident['unified']['sha256'],**ident['frozen']['freeze']}
for name,digest in control.items():assert sha(root.parent/'single_layer_force_mpc_v01_pilot4/controller'/name)==digest
hist=read(old/'evidence43.json')['runs']
checks={}
for tag in ('D1_repeat','MPC_09','MPC_10'):
    target=prior/'measurements'/tag
    for f,h in hist[tag]['hashes'].items():assert sha(prior/f)==h
    ev=read(target/'provider.json')
    audit=read(target/'audit43.json')
    with gzip.open(target/'wall.json.gz','rt') as stream:w=json.load(stream)
    rc={r['receipt_index']:r for r in w['command_receipts']}
    checks[tag]=dict(verified_hashes=len(hist[tag]['hashes']),requests=sum(e['event']=='request' for e in ev),
        positive=len(audit['actual_first_writes']),source_matches={f:sha(target/f)==sha(old/f) for f in ('bind43.py','reference43.py','grid43.py')})
    assert all(rc[r['receipt']]['applied'] and rc[r['receipt']]['native_steps']>0 for r in audit['actual_first_writes'])
    del w,rc
(d/'verified_inputs44.json').write_text(json.dumps(dict(live=len(ident['verified_live_files']),frozen=len(control),history=checks),indent=1))
