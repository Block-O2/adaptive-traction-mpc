# iHEAR implementation map

[Home](../../README.md) · [Run guide](../../docs/reproduction.md) · [System diagram](../../docs/architecture.md)

Use [the root launcher](../../ihear) and [CLI](cli.py). The CLI resolves [profiles](configs/), copies only registered inputs to a temporary working directory and keeps run products outside the checkout. The [runner](phase1/run.py) sets up isolation and dispatches the original entry points. The directory names inside `phase1` preserve dynamic imports and relative data paths.

| Area | Entry points |
|---|---|
| Proposed system | [RT7a](phase1/engine/rt7a/run_rt.py) · [providers](phase1/engine/rt7a/providers/) · [native sources](phase1/native/) · [build](phase1/tools/build_native.py) |
| Commissioned baseline | [B16](phase1/engine/rt7a/baseline_run.py) · [identification](phase1/engine/rt7a/liveid.py) · [baseline scoring](phase1/baselines/bl0_v1/reduce.py) |
| Human Identifier | [Observation listener](phase1/engine/rt7a/cd_listener.py) · [fitting and validation](phase1/engine/rt7a/continuous.py) · [publication](phase1/engine/rt7a/cd_switch.py) |
| Plant and settings | [Stage support code](phase1/core/stages/) · [CR12 model](phase1/core/stages/stage5_personalized_motion_learning/models/cr12_v0.xml) · [configuration](phase1/core/stages/stage5_personalized_motion_learning/configs/) |
| Evaluation | [Paired scoring](phase1/tools/score.py) · [audit](phase1/engine/rt7a/audit.py) · [archive verification](phase1/tools/verify.py) · [reference measurements](phase1/evidence/five/) |
| Next work | [Repetition](repetition/README.md) · [historical source](phase1/repetition/) |

## Fixed and learned policies

[Exact parameters](phase1/baselines/params.json) accompany the [R17v implementation](phase1/baselines/bl15_v1/) and [Phase and State policies](phase1/baselines/bl2_v1/). The [neural policy study](phase1/baselines/bl2_neural_v1/) contains [PPO](phase1/baselines/bl2_neural_v1/ppo.py), [inference](phase1/baselines/bl2_neural_v1/infer_n.py), [event inference](phase1/baselines/bl2_neural_v1/h_policy.py) and [evaluation](phase1/baselines/bl2_neural_v1/validation.py).

The [four actor files](phase1/baselines/data/checkpoints/) correspond to seeds 33293, 74021 and 93523 at updates 448, 320 and 192, plus event policy 146903 at update 64. The first three map 68 inputs to two outputs. The event policy maps 36 to four. The [inference manifest](phase1/baselines/bl2_neural_v1/protocol/frozen.json) retains the original actor digests. The [interface check](phase1/tools/check_bl.py) uses the included inputs only.

These are separate studies. State failed the shared quality criterion and the event policy encountered a protection failure in `htr_0082`. Older campaign scripts describe their original training and selection process. Resuming training needs private experiment state including `state.pt`, logs and scheduling records. The public verification target is inference and offline evidence.

## Provenance

[Input origins](phase1/evidence/package_origins.json) and [relocations](phase1/evidence/relocations.json) distinguish upstream file identities from the runnable snapshot. Historical manifests and embedded paths in earlier protocols document their original scope. The [public manifest](phase1/MANIFEST.json) defines the supported input set. Older workers under `engine`, including the native backend under `scratch`, support imports and audits. Launching individual workers bypasses setup performed by the CLI.
