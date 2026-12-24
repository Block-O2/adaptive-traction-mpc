# Interpreting the five-model comparison

[Home](../README.md) · [Results by model](experiments/README.md) · [Architecture](architecture.md)

## What changed between systems?

The study compares two complete approaches to personalization in a coupled robot–cuff–leg simulation. Each starts from the same nominal hip and knee angles. Their startup mechanics, identification procedures, references and command paths differ. A paired difference cannot isolate the contribution of any one component.

| Condition | Commissioned baseline (B16) | Proposed controller (RT7a) |
|---|---|---|
| Before motion | 7.025 s physical commissioning and 3.025 s recovery | 201 supported intervals, 1.005 s |
| Model in motion | Session fit held fixed | Startup fit with gated updates enabled |
| Observed updates during motion | None by design | No candidate published |
| Time charged to task metrics | Outward motion, hold and return | Same task boundaries |

The simulator uses physical parameters to assemble RT7a in loaded equilibrium. Establishing that preload in the physical world would take time. The startup estimator uses a prior and the current session's measurements. The simulator's ground truth supplies evaluation labels. See the [entry states](../research/ihear/phase1/evidence/five/entry.csv) and [differences](../research/ihear/phase1/evidence/five/entry_delta.csv).

## What does lower force mean?

For each 5 ms interval we use the Euclidean norm of the human-side cuff force at the left endpoint. Its integral equals mean force times task duration. The same convention applies to moment. The terminal sample contributes no extra interval. Peak values on this grid can differ from peaks at the 0.25 ms physics step.

For one pair let **T** denote duration and **F** mean force. Subscripts B and R identify the two controllers. The exact reduction in force integral splits into two terms.

| Term | Per-pair contribution | Share across the five pairs |
|---|---|---:|
| Duration | (Tᴮ − Tᴿ) × (Fᴮ + Fᴿ) / 2 | 74.63% |
| Mean force | (Fᴮ − Fᴿ) × (Tᴮ + Tᴿ) / 2 | 25.37% |

Each share divides the sum of one term by the total reduction. This arithmetic splits the interaction symmetrically. It cannot predict the result of a speed-matched intervention. [Full precision](../research/ihear/phase1/evidence/five/force_split.csv)

![Force and moment for the five pairs](../assets/ihear/03_loads.png)

## What did the movement cost?

Tracking RMS uses the norm of the two joint errors against each controller's own logged reference. Knee RMS increased from 0.497° to 1.274°. Jerk RMS uses the second finite difference of true joint velocity on each time grid. It fell by 52.23% at 5 ms and 39.13% at 0.25 ms. A smoother movement can still follow its reference less closely.

Mean minimum shank clearance fell from 11.52 to 8.25 mm. Cuff clearance narrowed in every pair, reaching 1.116 mm for the shorter model. Simulated limits constrain these results. They do not establish acceptable loads or clearances for human use.

![Nominal case showing earlier hold and larger knee tracking errors](../assets/ihear/05_P00_motion.png)

## Scope

Each pair uses seed 44104 with zero added sensor noise, bias or delay. Mass and length vary together within their respective pairs of segments. Passive stiffness and damping remain fixed. These are five prescribed sensitivity cases with one completed run per controller and model. There are no participant data, confidence intervals or estimates of population-level efficacy. Active muscle forces, uncertain preload and independent segment changes remain open questions.
