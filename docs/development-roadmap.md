# Research roadmap

[Home](../README.md) · [Evidence](experiments/README.md) · [Earlier work](research-notes/README.md)

## Established scope

The [current study](overview.md) concerns single-cycle control of a passive simulated leg under known experimental conditions. It includes paired motion and load measurements, an audit of applied models and a separate timing study. The strict timing target remains open.

## Repetition

The [multi-cycle work](../research/ihear/repetition/README.md) motivates three questions for future protocols.

1. Does using one return trajectory to shape the next outward motion reduce peak force across different anatomies?
2. How much cumulative moment, tracking error and clearance does the change cost over a full session?
3. After withdrawing a correction, which state differences disappear and which time or load costs persist?

A useful comparison would hold the controller parent, initial model, task boundaries and scoring rules fixed and retain failures at cycle transitions. The existing repeated-motion examples used an earlier parent.

## Further validation

Separating the effects of supported initialization, planning and model publication requires controlled comparisons. Sensor noise, preload uncertainty and independent changes in segment parameters remain untested by the five-model study. The strict host-clock misses need separate investigation before making any real-time claim. Physical testing and human-participant studies lie outside the evidence here.
