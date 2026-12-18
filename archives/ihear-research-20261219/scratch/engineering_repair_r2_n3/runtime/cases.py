from pathlib import Path
import json,hashlib
ROOT=Path(__file__).resolve().parent
MAIN=Path('/home/research/coding/adaptive-traction-mpc-fgdw')
STAGE=MAIN/'stages/stage5_personalized_motion_learning'
MATRIX=json.loads((STAGE/'docs/high_rom_v1/PHASE_B_MATRIX.json').read_text())
INTERFACE=json.loads((STAGE/'docs/adaptive_human_online_interface_v1/EXPERIMENT_CONTRACT.json').read_text())
def registered():
    cases=list(INTERFACE['cases'])
    for c in MATRIX['cases']:
        if c['candidate']=='high_rom_sync_feedback_v1' and c['sha256'] not in [r['sha256'] for r in cases]:
            cases.append(dict(id=c['case_key'],path=c['path'],sha256=c['sha256'],case=json.loads((MAIN/c['path']).read_text())))
    for c in cases:
        assert hashlib.sha256((MAIN/c['path']).read_bytes()).hexdigest()==c['sha256']
        assert json.loads((MAIN/c['path']).read_text())==c['case']
    return cases

