# iHEAR | Personalized Model Predictive Control for Robot-Assisted Leg Rehabilitation

iHEAR studies how a robot can guide a leg through deep flexion and back while limiting the force at the supporting cuff. It combines **model predictive control (MPC)**, online identification of human limb dynamics and **200 Hz feedback**. In MuJoCo, an xMate CR12 arm supports a passive leg through a cuff on the shank.

[Download full MP4 · 83 s at 1×](https://raw.githubusercontent.com/Block-O2/adaptive-traction-mpc/main/assets/ihear/iHEAR_B16_vs_RT7a_P00-P04.mp4) · [Download highlights · 21 s at 4×](https://raw.githubusercontent.com/Block-O2/adaptive-traction-mpc/main/assets/ihear/highlights.mp4) · [Figures (PDF)](research/ihear/phase1/evidence/five/iHEAR_Figures.pdf) · [Run guide](docs/reproduction.md)

![P00 at 2× speed. The baseline on the left and personalized MPC on the right guide the nominal leg through flexion and return, with synchronized cuff loads and joint angles.](assets/ihear/p00-standard-2x.gif)

*P00 · Nominal leg at 2× speed. Both panels share a task clock and hold their final frame after completion. [Video chapters](assets/demos/README.md)*

**All five simulated leg models showed lower integrated, mean and peak cuff force, as well as lower joint jerk.** Across the five models, integrated force fell by 29.25%. The trade-offs included higher cuff moments, a 0.676° increase in joint tracking RMS error and less clearance above the bed.

## How the controller plans and adapts

![Measurements feed the Human Identifier and control loop. A gated model update connects identification to planning, feedback and the MuJoCo plant.](assets/figures/ihear-feedback.svg)

**Planning to the endpoint.** Every 50 ms, the planner compares new hip and knee trajectories with the rest of the current plan. It predicts motion and cuff loads over the entire remaining outward or return movement, including the final deceleration.

The [MPC objective](research/ihear/phase1/engine/BAT-0/score.py) balances cuff loading, progress and smoothness. It integrates force magnitude and normalized distance to the goal, with penalties on squared acceleration and jerk. The [trajectory search](research/ihear/phase1/engine/BAT-0/search.py) checks joint limits, bed clearance and peak force and moment. The objective places no direct penalty on cumulative moment.

**Human Identifier.** Robot kinematics and six-axis cuff measurements inform estimates of limb geometry and effective joint dynamics. The baseline (B16) freezes its model after commissioning. The proposed controller (RT7a) personalizes its initial model from static support measurements. It fits an updated model 0.28 s into the task and every 20 ms thereafter.

**Multi-rate control.** A 20 Hz planner supplies the motion reference. At 200 Hz, the feedback loop uses fresh measurements to predict the response and check each command. MuJoCo integrates the coupled system at 4 kHz.

[Architecture](docs/architecture.md) · [Identification results](assets/ihear/09_identification.png) · [Implementation](research/ihear/README.md)

## Five paired simulations

Both controllers ran on a nominal leg and four variants with ±20% segment mass or ±5% segment length. Each task began at 5° hip and 10° knee flexion, reached 120° at both joints, held for at least 0.5 s and returned. All ten tasks met the endpoint and simulated physical checks.

<details>
<summary><strong>Segment mass</strong> · P01 (−20%) and P02 (+20%) · 4× speed</summary>

![Paired simulations with lighter and heavier thigh and shank segments, shown in sequence at 4× speed.](assets/ihear/p01-p02-mass-4x.gif)

</details>

<details>
<summary><strong>Segment length</strong> · P03 (−5%) and P04 (+5%) · 4× speed</summary>

![Paired simulations with shorter and longer thigh and shank segments, shown in sequence at 4× speed.](assets/ihear/p03-p04-length-4x.gif)

</details>

| Task metric · five-model mean | Baseline (B16) | Proposed (RT7a) | Change |
|---|---:|---:|---:|
| Duration (s) | 15.582 | 12.032 | −22.78% |
| Integrated force (N·s) | 1,215.49 | 860.01 | −29.25% |
| Mean force (N) | 78.01 | 71.48 | −8.37% |
| Peak force (N) | 115.57 | 102.75 | −11.09% |
| Jerk RMS at 5 ms (rad/s³) | 11.122 | 5.313 | −52.23% |
| Jerk RMS at 0.25 ms (rad/s³) | 16.214 | 9.869 | −39.13% |
| Integrated moment (N·m·s) | 78.246 | 82.883 | +5.93% |
| Mean moment (N·m) | 5.022 | 6.889 | +37.17% |
| Peak moment (N·m) | 15.702 | 15.975 | +1.74% |
| Joint tracking RMS error (°) | 0.721 | 1.397 | +0.676° |

Tracking errors are measured against each controller's own reference trajectory.

**Why did integrated force fall?** Shorter motion accounted for 74.63% of the reduction and lower mean force for 25.37%. A speed-matched comparison remains open.

![Contribution of shorter duration and lower mean force to each model's reduction in integrated force](assets/ihear/04_force_partition.png)

**Why did the initial models stay active?** Across 2,940 online fits, RT7a performed 100 model-update evaluations. Of these, 35 showed insufficient excitation and 65 showed insufficient predictive improvement on held-out measurements. All five tasks therefore retained their personalized startup models. These five pairs cannot establish a benefit from switching.

**Limits.** Mean minimum clearance fell from 4.22 to 1.76 mm at the cuff and from 11.52 to 8.25 mm at the shank. The simulations used zero added noise and different startup procedures. RT7a began in supported equilibrium. Physical setup time is excluded. The [experiment index](docs/experiments/README.md) details five startup failures and a commissioning acceleration overrun under the task criterion.

[Individual runs](research/ihear/phase1/evidence/five/task.csv) · [Identification checks](research/ihear/phase1/evidence/five/L6_decisions.csv) · [Metric definitions](docs/overview.md)

## Computation and independent timing tests

**Scientific simulation.** On an Intel Core i9-14900HX under WSL2, mean task wall time fell from 34.481 to 7.265 s. The proposed controller's mean per-run 99th percentile feedback interval was 4.751 ms. The longest interval reached 11.044 ms.

**Online switching under a strict host clock.** A separate test used seven cases in two orders. RT7a made [17 model switches](research/ihear/phase1/evidence/realtime/rt_switch.csv) across 14 runs. After each switch, the simulator applied the first command and then executed a plan computed with the new model. Two switches occurred in runs that later stopped.

**Strict timing remains unresolved.** Only [11 of 14 runs](research/ihear/phase1/evidence/realtime/rt_verdict.csv) completed. Three missed the command window. All evidence is from simulation. Hardware performance and outcomes in human participants remain untested.

[Simulation timing](assets/ihear/10_compute.png) · [Strict timing results](assets/ihear/11_Final_C_realtime.png)

## Getting started

From the repository root, inspect the evidence and preview a paired run with Bash and Python 3.10.

```bash
./ihear verify
./ihear catalog
./ihear run --controller both --person P00 --dry-run
```

The [run guide](docs/reproduction.md) covers native dependencies, policy loading and paired simulation. See the [code map](research/ihear/README.md) for the current implementation and [research notes](docs/research-notes/README.md) for earlier control and learning studies.

## Next question · Repetition

Can one cycle's return motion guide the next outward movement without increasing cumulative moment? Early tests found that mirroring a trajectory could increase moment even when motion looked smoother. [Repetition research](research/ihear/repetition/README.md) describes the corrections, withdrawal tests and open questions.

[Research roadmap](docs/development-roadmap.md) · [Assets and licensing](docs/third-party.md)
