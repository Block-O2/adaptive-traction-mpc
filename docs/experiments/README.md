# Experiment index

[Home](../../README.md) · [Metric definitions](../overview.md) · [Research notes](../research-notes/README.md) · [Run guide](../reproduction.md)

## Five paired simulations

Each cell reports **B16 → RT7a**. Duration excludes commissioning and initial support. Mass and length changes apply to both thigh and shank. All ten completed tasks met the simulated endpoint and physical checks across 552,280 native task steps.

| Model | Change | Duration (s) | Force integral (N·s) | Moment integral (N·m·s) |
|---|---|---:|---:|---:|
| P00 | Nominal | 16.000 → 12.030 | 1,237.49 → 859.14 | 79.04 → 82.83 |
| P01 | Mass −20% | 15.500 → 12.035 | 1,134.08 → 799.97 | 72.93 → 74.42 |
| P02 | Mass +20% | 15.495 → 12.030 | 1,286.22 → 919.61 | 83.46 → 91.34 |
| P03 | Length −5% | 15.470 → 12.035 | 1,240.86 → 881.79 | 80.84 → 82.85 |
| P04 | Length +5% | 15.445 → 12.030 | 1,178.78 → 839.53 | 74.95 → 82.96 |

Each direction has a 10 s limit. The endpoint tolerances are 1° and 2°/s per joint. The hold must last at least 0.5 s. The headline changes use the ratio of the two five-model means. The summary also reports the mean of five pairwise percentages.

| Question | Source |
|---|---|
| What was simulated? | [Human models](../../research/ihear/phase1/evidence/five/subjects.csv) · [Parameters](../../research/ihear/phase1/evidence/five/parameters.csv) · [Task entry](../../research/ihear/phase1/evidence/five/entry.csv) |
| How did each task proceed? | [Individual runs](../../research/ihear/phase1/evidence/five/task.csv) · [Phases](../../research/ihear/phase1/evidence/five/phases.csv) · [All pairs](../../research/ihear/phase1/evidence/five/paired.csv) |
| Where do the headline values come from? | [Group means](../../research/ihear/phase1/evidence/five/summary.csv) · [Force decomposition](../../research/ihear/phase1/evidence/five/force_split.csv) · [Figure book](../../research/ihear/phase1/evidence/five/iHEAR_Figures.pdf) |
| What reached the controller? | [Identification](../../research/ihear/phase1/evidence/five/identification.csv) · [Model commits](../../research/ihear/phase1/evidence/five/commits.csv) · [Execution audit](../../research/ihear/phase1/evidence/five/modules.csv) |
| What can be checked offline? | [Run ledger](../../research/ihear/phase1/evidence/five/attempts.csv) · [Array digests](../../research/ihear/phase1/evidence/array_hashes.json) · [Nominal replay comparison](../../research/ihear/phase1/evidence/validation/compare_P00.json) |

### Exceptions and margins

- Five initial RT7a launches exited before control because a CPU affinity input was missing. Each recorded zero physical steps. The original study retained those exits and assigned new labels after restoring the input. The ledger contains 15 attempts.
- Applying the task acceleration criterion retrospectively to B16 commissioning on P01 flags 30 steps, peaking at 1.381 times that limit. The task checks start after commissioning.
- Peak moment increased by 1.74% across the group. Every pair had a smaller minimum clearance for both the cuff and the shank. These outcomes limit claims about interaction quality.

### Host cost during scientific simulation

B16 ran first. Host load was uncontrolled. Each controller has one observation per model on an i9-14900HX under WSL2 with MuJoCo 3.10.0. Intervals measure successive task capture boundaries. Averages give each run equal weight, including averages of per-run percentiles.

| Measure | B16 | RT7a |
|---|---:|---:|
| Task wall time (s) | 34.481 | 7.265 |
| Mean interval (ms) | 11.058 | 3.019 |
| Mean per-run P99 (ms) | 17.005 | 4.751 |

[Host measurements](../../research/ihear/phase1/evidence/five/compute.csv) · [Timing figure](../../assets/ihear/10_compute.png)

## Strict host-clock test

The independent timing study used P00, Bk, Tx, Ty, C06, C14 and R06 in two orders. For the 14 enforced runs without injected faults, 4/7 completed in forward order and 7/7 in reverse order. Bk, Ty and C14 encountered `NO_NATIVE_WRITE_WINDOW`. Their first rejected writes missed the deadline by 0.147, 2.083 and 0.823 ms respectively. Diagnostic runs have a separate denominator.

The write contract targets a particular native step. For release time R and readback A the window is R + 4.75 ms < A ≤ R + 5 ms. Acknowledgement and first physical effect are later events. The P99 time to the first physical step was 6.608 ms. Strict qualification remains unmet.

![Strict timing results and rejected writes](../../assets/ihear/11_Final_C_realtime.png)

[Verdicts](../../research/ihear/phase1/evidence/realtime/rt_verdict.csv) · [Quantiles](../../research/ihear/phase1/evidence/realtime/quantiles.csv) · [Cross-check](../../research/ihear/phase1/evidence/five/Final_C_independent.csv)

## Earlier experiments

| Material | Location |
| --- | --- |
| Single-link retained results | [Stage-1 final results](../../stages/stage1/results/final/) |
| Planar linkage validation | [Stage-2 summary](../../stages/stage2_linkage/docs/MUJOCO_STAGE2_VALIDATION_SUMMARY.md) |
| Full-3D plant and engineering validation entry points | [Stage-3 guide](../../stages/stage3_full3d/README.md) |
| Adaptive-control simulation studies | [Stage-4 evidence map](../../stages/stage4_adaptive_control/docs/research/STAGE4_EVIDENCE_MAP.md) |
| Baseline/generalization reporting | [Stage-4 report evidence map](../../stages/stage4_adaptive_control/docs/research/STAGE4_REPORT_VALIDATION_EVIDENCE_MAP.md) |
| Corrected High-ROM engineering checkpoint | [Compact package](../../stages/stage4_adaptive_control/results/summaries/phase3a_corrected_high_rom/README.md) |
| Failed preregistered PD gain-selection record | [Negative evidence](../../stages/stage4_adaptive_control/results/negative_evidence/pd_gain_selection_v1/) |

## Archived studies

The archived Stage 5 studies use their original protocols. Links below pin a separate research snapshot at commit `11af82a7`. The current iHEAR runtime includes selected dependencies for the supported simulation paths.

| Material | Location |
| --- | --- |
| Stage-5 experiment/specification history | [Stage-5 docs](https://github.com/Block-O2/adaptive-traction-mpc/tree/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/stages/stage5_personalized_motion_learning/docs) |
| Isolated coordination, timing and learning studies | [Side studies](https://github.com/Block-O2/adaptive-traction-mpc/tree/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/research/side_studies) |
| Selected later research packages | [Versioned packages](https://github.com/Block-O2/adaptive-traction-mpc/tree/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/research_archive/packages) |
| Retained results and comparison conditions | [Experimental evidence](https://github.com/Block-O2/adaptive-traction-mpc/blob/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/EXPERIMENTAL_EVIDENCE.md) |
| File identities, selection and missing historical assets | [Archive manifest](https://github.com/Block-O2/adaptive-traction-mpc/blob/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/ARCHIVE_MANIFEST.md) |
| Environment and reproduction commands | [Reproduction guide](https://github.com/Block-O2/adaptive-traction-mpc/blob/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/REPRODUCTION_GUIDE.md) |
| Previously executed checks and remaining limitations | [Verification record](https://github.com/Block-O2/adaptive-traction-mpc/blob/11af82a7ee35ae3c8e41e4b84d235a494b117d8d/ARCHIVE_VERIFICATION.md) |
