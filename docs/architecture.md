# From measurements to motion

[Home](../README.md) · [Study design](overview.md) · [Code map](../research/ihear/README.md)

![Multi-rate feedback and identification diagram](../assets/figures/ihear-feedback.svg)

## Human Identifier

The controller observes the robot and the six components of the cuff wrench. A session estimate describes hip position in the motion plane, thigh length, knee-to-cuff distance and effective joint dynamics. A good torque prediction can coexist with uncertain individual parameters.

The [baseline adapter](../research/ihear/phase1/engine/rt7a/baseline_run.py) calls the [commissioning identifier](../research/ihear/phase1/engine/rt7a/liveid.py). It collects 352 samples per session, processes them sequentially at the end of identification and retains the fitted dynamics and residual correction through the task.

For RT7a, static support measurements initialize the model. The [listener](../research/ihear/phase1/engine/rt7a/cd_listener.py) receives time-ordered observations. The [continuous estimator](../research/ihear/phase1/engine/rt7a/continuous.py) first fits at 0.280 s and then every 20 ms. Candidate validation, [switching](../research/ihear/phase1/engine/rt7a/cd_switch.py) and execution are separate events. A candidate can influence control only after a successful handover.

| Recorded across five RT7a tasks | Count |
|---|---:|
| Observations including terminal samples | 12,037 |
| Fits | 2,940 |
| Validation events | 100 |
| Switch proposals / model commits | 0 / 0 |
| Verified plans | 1,200 |
| Feedback intervals | 12,032 |

Of the 100 validation events, 35 had insufficient excitation and 65 showed too little gain on held-out measurements. The startup model remained active throughout motion.

[Estimator decisions](../research/ihear/phase1/evidence/five/L6_decisions.csv) · [Commit records](../research/ihear/phase1/evidence/five/commits.csv) · [Module checks](../research/ihear/phase1/evidence/five/modules.csv)

![Prediction errors and distinction between estimated and applied models](../assets/ihear/09_identification.png)

The offline evaluation uses a fixed grid of 3,072 joint states and accelerations. It measures RMS two-joint torque prediction error, including the applied residual if present. The mean across models was 0.608 N·m for B16 and about 0.000098 N·m for RT7a. The nominal prior already matched the nominal dynamics. Fitting slightly increased error in that case. The near-zero RT7a result depends on the idealized measurement and preload conditions described in the [study design](overview.md).

## Planning and feedback

The [RT7a entry](../research/ihear/phase1/engine/rt7a/run_rt.py) coordinates planning, native feedback and the simulated plant. A separate [planning worker](../research/ihear/phase1/engine/rt7a/providers/upper.py) supplies references on a 50 ms cycle. Every 5 ms the feedback path uses the current estimate and measurements, predicts the response and checks the proposed command. A write and its acknowledgement have separate timestamps. Twenty 0.25 ms physics steps span one feedback interval.

In the five tasks the initial interval used the final support command. Of 12,032 new task receipts, 12,027 preceded further integration. The five terminal receipts had no subsequent step. This distinction matters when attributing an observed motion to a command.

## Which clock?

Simulation time determines the scored trajectory. Host time measures elapsed computation. The independent strict test adds a deadline on the native write path. A timely plan alone cannot establish timely actuation. The [timing records](experiments/README.md#strict-host-clock-test) retain rejected writes and distinguish readback, acknowledgement and first physical effect.

For the earlier adaptive MPC design see the [Stage 4 schematic](../assets/figures/control-architecture.svg) and [research record](../stages/stage4_adaptive_control/docs/research/CURRENT_STATE.md).
