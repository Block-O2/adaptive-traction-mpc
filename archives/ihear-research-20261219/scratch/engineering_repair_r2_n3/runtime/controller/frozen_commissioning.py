"""Use the archived nominal P5 handoff belief without executing a Human Identifier."""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import pickle
from types import SimpleNamespace

from baseline import rt

NOMINAL_CASE = 'd9f4d636b98db5792cf4b50915f4509bf2274c1c80764d6d8629bf22e3ae9b96'
INPUTS = Path('/data/evidence/single_layer_force_mpc_v01_pilot5/S/measurements/sci_full_C3_0/inputs.pkl')
INPUT_SHA = '4756a57e961dce5a589b4f132e035c14dea7450a456224063b0cfffb430d082b'


class FrozenBelief:
    def __init__(self, belief):
        self.belief = belief
        self.sequence = belief.sequence
        self.weights_nm = belief.state_residual_weights_nm.copy()
        self.residual_update_count = belief.residual_update_count
        self.dynamics = SimpleNamespace(beta=belief.beta.copy(), accepted_updates=belief.accepted_beta_update_count)

    def snapshot(self):
        return self.belief


def archived_handoff(case_hash, evidence):
    if case_hash != NOMINAL_CASE:
        raise ValueError('No registered frozen belief for this case')
    data = INPUTS.read_bytes()
    if sha256(data).hexdigest() != INPUT_SHA:
        raise ValueError('P5 nominal inputs digest mismatch')
    belief = pickle.loads(pickle.loads(data)[0])['belief']
    record = dict(source=str(INPUTS), input_sha256=INPUT_SHA, case_sha256=case_hash,
                  sequence=belief.sequence, identifier='OFF', historical_belief=belief.value_state_record())
    def restore(samples, rom_human):
        if rt._jsonable(asdict(rom_human)) != rt._jsonable(asdict(belief.rom_human)):
            raise ValueError('P5 handoff ROM parameters disagree')
        evidence.write_text(json.dumps(dict(record, commissioning_samples=len(samples), fit_performed=False),indent=2))
        provenance = SimpleNamespace(record=lambda:dict(source='R0_FROZEN_P5_NOMINAL_BELIEF',fit_performed=False))
        return provenance, FrozenBelief(belief), []
    return restore

