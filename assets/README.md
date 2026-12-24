# Research media

[Home](../README.md) · [Replay chapters](demos/README.md) · [Sources and rights](../docs/third-party.md)

## iHEAR

[Download full MP4 · 83 s at 1×](https://raw.githubusercontent.com/Block-O2/adaptive-traction-mpc/main/assets/ihear/iHEAR_B16_vs_RT7a_P00-P04.mp4) · [Download highlights · 21 s at 4×](https://raw.githubusercontent.com/Block-O2/adaptive-traction-mpc/main/assets/ihear/highlights.mp4)

| Loop | Source interval | Playback |
|---|---:|---:|
| [P00 · Nominal leg](ihear/p00-standard-2x.gif) | 0.00–17.00 s | 2× · 8.50 s |
| [P01 and P02 · Segment mass](ihear/p01-p02-mass-4x.gif) | 17.00–50.04 s | 4× · 8.26 s |
| [P03 and P04 · Segment length](ihear/p03-p04-length-4x.gif) | 50.04–83.00 s | 4× · 8.24 s |

The [original media manifest](ihear/sha256.json) covers the two MP4 files, the [still frame](ihear/paired-replay.png) and six figures. Check the three GIFs separately with `sha256sum -c assets/ihear/loops.sha256` from the repository root using the [loop checksums](ihear/loops.sha256).

| Topic | Material |
|---|---|
| System | [Current feedback loop](figures/ihear-feedback.svg) · [Human Identifier](ihear/09_identification.png) |
| Interaction | [Five pairs](ihear/03_loads.png) · [Force decomposition](ihear/04_force_partition.png) · [Nominal motion](ihear/05_P00_motion.png) |
| Performance | [Scientific clock](ihear/10_compute.png) · [Strict host clock](ihear/11_Final_C_realtime.png) |
| All figures | [Eleven-figure PDF](../research/ihear/phase1/evidence/five/iHEAR_Figures.pdf) |

## Earlier stages

The [Stage 4 diagram](figures/control-architecture.svg), [fixed and adaptive MPC replay](../stages/stage4_adaptive_control/results/media/readme/hero_fixed_vs_adaptive.gif), [source manifest](../stages/stage4_adaptive_control/results/controller_validation/visualization_sources/visualization_source_manifest.json) and [video manifest](../stages/stage4_adaptive_control/results/summaries/professor_video_manifest.json) document the earlier study. The [Stage 2 animation](../stages/stage2_linkage/results/final/nominal_full_cycle.gif) illustrates planar motion. See [research notes](../docs/research-notes/README.md) for the archived Stage 5 work.
