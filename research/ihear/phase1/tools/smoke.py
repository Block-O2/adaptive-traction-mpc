"""Compile separately first. Load the Phase 1 interfaces without a rollout or a training step."""
from pathlib import Path
import os
import subprocess
import sys

root = Path(os.environ['IHEAR_ROOT'])
rt = Path.cwd()
sys.path.insert(0, str(rt))
import baseline_run

case = baseline_run.settings(0, 'dev', 0)
assert case['execution_mode'] == 'SCIENTIFIC_SIMULATION'
assert baseline_run.case_for(case['qualification_case'])['case_key']
print('B16 settings and commissioning adapter loaded')
probe = """
from pathlib import Path
import hashlib, json
from common import lab, rt
import fast_native, bat6, local_kernels, guard6, task_core
import continuous
from cd_assets import prepare
for name, digest in json.loads(Path('work/native.json').read_bytes()).items():
    p = Path(__import__('os').environ['IHEAR_ROOT']) / name
    assert hashlib.sha256(p.read_bytes()).hexdigest() == digest
assert rt is lab.rt
print('RT7a provider, identifier and five native extensions loaded')
"""
subprocess.run(['bash', 'lab.sh', '-c', probe], check=True)
print('Load check complete. No simulation steps executed.')
