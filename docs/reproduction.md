# Running iHEAR

[Home](../README.md) · [Code map](../research/ihear/README.md) · [Reference data](experiments/README.md)

Use the repository root and a normal checkout that preserves file bytes and executable permissions. All commands below use Bash. Choose an existing Python interpreter with `IHEAR_PYTHON` if `python3` is not the intended one.

## Inspect the archive

```bash
export IHEAR_PYTHON="$(command -v python3)"
./ihear verify
./ihear catalog
./ihear run --config default --person P00 --dry-run
```

These checks use the Python standard library. Verification checks the [public input hashes](../research/ihear/phase1/MANIFEST.json), baseline selection, actor weights, original delivery records, P00 comparison, timing verdicts and [presentation assets](../assets/ihear/sha256.json). Expect ten tasks, 552,280 task steps, five pre-control exits, 11/14 strict completions, 34 policy inputs and four actors. The catalog prints stored measurements.

A hash failure indicates missing or changed inputs. Use a clean checkout of the same revision and check for text conversion. Preserve the original digests. Never disable checks or substitute a training checkpoint for an actor.

## Build and load

The validated host was WSL2 with Ubuntu 24.04.3, Linux x86-64, Landlock ABI 3, CPython 3.10.21 and GCC/G++ 13.3. Use a Linux filesystem. Runtime checks require Python 3.10, the Python development headers, Bash, a C++17 compiler, binutils, coreutils, `/proc`, CPU affinity and Landlock read isolation. Keep the interpreter in a dedicated environment outside the checkout.

- [Scientific dependencies](../research/ihear/phase1/requirements.txt) include NumPy 2.2.6 with its bundled OpenBLAS, SciPy 1.15.3, MuJoCo 3.10.0 with its headers and shared library, and Ruckig 0.12.2.
- [Additional baseline dependencies](../research/ihear/phase1/requirements-bl.txt) include PyTorch 2.7.1. The policy check used CPU tensors with the +cu128 build.
- RT7a needs six distinct available logical CPU IDs other than 2. The recorded allocation uses 15, 23, 10, 26, 25 and 27. The fallback allocation and other machines remain unverified.

```bash
./ihear smoke
./ihear bl
```

The smoke check builds five native extensions and loads both controller paths without advancing the plant. The baseline check exercises three synthetic callbacks, four deterministic actor evaluations and a small generalized advantage estimation example. It does not train, resume an optimizer or execute the historical validation matrix. Builds retain the original floating-point flags. Binary identity can depend on compiler metadata and library paths.

## Run a scientific simulation

Run the following manually when a paired simulation is intended. It advances the physical model and writes new data outside the repository.

```bash
./ihear run --controller both --person P00
./ihear list
./ihear show
```

Use `B16` or `RT7a` to run a single controller. Paired mode runs B16 first, then RT7a, and invokes the original score comparison. Only paired mode checks both arrays and task metrics. P01–P04 use an archived P00 identification fingerprint for the cross-case audit after both simulations have closed.

| Model | P00 | P01 | P02 | P03 | P04 |
|---|---|---|---|---|---|
| Change | Nominal | Lighter | Heavier | Shorter | Longer |

Presets are [default](../research/ihear/configs/default.json), [b16](../research/ihear/configs/b16.json) and [rt7a](../research/ihear/configs/rt7a.json). A custom JSON file must contain exactly `{"controller":"both","person":"P00"}` with values chosen from the supported names. Explicit options take precedence. Preview settings before a run.

```bash
./ihear run --config rt7a --person P03 --dry-run
./ihear run --config b16 --person P02 --dry-run
```

## Read the output

Each run creates a new directory in `~/ihear-public-results`. Set `IHEAR_RESULTS` to another location outside the checkout if needed. Use `./ihear show RUN_ID` for an earlier run. Inspect `summary.json`, per-stage logs and `compare_P00.json` for a nominal pair. Preserve failed outputs. The raw traces generated during a simulation can be large.

The [nominal reference](../research/ihear/phase1/evidence/validation/compare_P00.json) covers 11 B16 and 12 RT7a arrays, plus 48 task fields per controller. The release checks re-scored existing P00 trajectories in the recorded environment. This checkout carries hashes and compact evidence. It omits full trajectory archives, historical training queues and optimizer states. Other hosts, the four additional paired reruns and strict real-time execution remain outside the release checks.
