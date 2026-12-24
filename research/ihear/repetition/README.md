# Repetition research

[Current implementation](../README.md) · [Roadmap](../../../docs/development-roadmap.md) · [Original research digest](../phase1/evidence/conclusions.md)

A session of repeated cycles raises a different question from a single successful return. Can information from one cycle improve the next without carrying an unwanted correction forward?

| Historical study | Observation | Limit |
|---|---|---|
| [Two cycles](../phase1/repetition/REP-1/) | Natural transition took 15 ms. A fixed 200 ms support interval added 15.9015 N·s to the session force integral. | Both strict attempts stopped before handover. |
| [Continuous session](../phase1/repetition/REP-2/) | A nominal 30-cycle session completed 29 handovers. Cycle five held for one extra feedback interval. | The stable later cycles establish repeatability for that nominal case only. |
| [Mirroring and withdrawal](../phase1/repetition/REP-3/) | Full mirroring increased integrated moment by 23.60%. A 20% knee correction reduced outbound peak force by 3.68% and jerk RMS by 5.40%, with integrated moment up 4.11%. | Phase-aligned residuals became small after withdrawal. Elapsed time remained spent. |

These trials used an earlier controller parent. They do not establish repeated-motion performance for RT7a. Keep the linked inputs frozen. Develop future session adapters in this directory with separate protocols, outputs and scoring for individual cycles and full sessions. No repeated-motion campaign is part of the public simulation command.
