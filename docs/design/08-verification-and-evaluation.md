# 08 — Verification and evaluation

Verification asks "does each part do what its specification says?" Evaluation asks "how well does the whole system find and track whales?" Both are automated.

## 1. Test layers

| Layer | Tool | What it proves | Examples |
|---|---|---|---|
| Python unit | pytest | Each reference function matches its definition | Cone angle and side for known geometry; plane wave peaks at the right beam; white noise reads 10·log₁₀σ²; parabolic refinement ≤ 0.2° on a noiseless source; Kalman converges on a constant-rate target; resolver picks the correct side on synthetic tracks and never resolves on a straight course; CRC check value; COBS round trip; codec round trip; `tl_params.h` up to date |
| C unit | host test runner | Core primitives in isolation | FFT against a direct DFT; paired real FFT against two separate transforms; CRC and COBS vectors shared with Python |
| Golden vectors | C host runner writes outputs, Python compares | C core equals the reference on full frames | Beams, detections and track states on three cases |
| Target equivalence | QEMU + Python decoder | The Cortex-M4F build behaves like the host build | Decoded telemetry from QEMU equals host telemetry within 1 LSB of each quantised field |
| System evaluation | `python -m towline evaluate` | Performance against ground truth | Metrics below, on the scenario suite and Monte Carlo seeds |

### Golden-vector cases

| Case | Content | Exercises |
|---|---|---|
| `plane_wave` | 4 s, one stationary broadband source at 60°, high SNR | Steering signs, normalisation, interpolation |
| `demo_turn_excerpt` | 12 s of the demo spanning the turn | Two sources, moving bearings, track updates |
| `noise_only` | 6 s of ambient noise | Floor estimate, no false confirmations |
| `crossing_full` | 120 s crossing scenario, seed 0 | Class gate (fires on 82 pairs), coasting, track deletion |

**Tolerances:** beam power ±0.05 dB; detection count equal and bearings ±0.05°; identical track IDs and statuses per frame; track θ ±0.05°. Differences come from float32 (C) against float64 (Python) and from the steering recurrence. If a detection lies within 0.05 dB of the threshold, the comparison reports it as a borderline mismatch instead of failing silently either way.

## 2. Scenario suite

| Scenario | Duration | Setup | Used for |
|---|---|---|---|
| `demo_turn` | 150 s | Vessel 3 m/s heading 000°, 45° starboard turn at 3°/s starting at 60 s. Whale 3 km at 320° (port, θ ≈ 40°), drifting 1 m/s west, SNR −8 dB. Ship 4 km at 260° (port, θ ≈ 100°), 5 m/s northbound, SNR −3 dB, continuous. | Demo video, EVAL-1, EVAL-4 |
| `straight_course` | 120 s | As `demo_turn` with no turn | Resolver must stay unresolved |
| `noise_only` | 120 s | Ambient only | EVAL-3 false tracks |
| `crossing` | 120 s | Ship passes through the whale's cone angle on a straight course | Identity swaps (reported, no target) |
| SNR sweep | 60 s per run | `demo_turn` geometry, ship off, whale SNR −18 … −3 dB in 3 dB steps | EVAL-1, EVAL-2 curves |

Monte Carlo: 10 seeds per scenario or sweep point. A seed changes the call sequence, the noise and the source start positions by up to ±5° and ±10 % range.

## 3. Metric definitions

- **Detection probability, per frame.** Among frames where the whale is `active` and 20° ≤ θ ≤ 160°: the fraction with a detection within 5° of the true cone angle.
- **False detections.** Detections farther than 10° from every active source, per frame.
- **Bearing error.** For frames with an active whale and a confirmed track within 5° of truth: θ_track − θ_true. Reported as median |error|, 95th percentile |error| and bias.
- **Track coverage.** The fraction of active-whale frames covered by a confirmed track assigned to the whale.
- **Track breaks.** The number of distinct confirmed track IDs assigned to the whale over the run (ideal: 1).
- **False tracks.** Confirmed tracks that never come within 10° of any source.
- **Side resolution.** Per seed: correct, wrong or unresolved; and the delay from the end of the turn to the decision.

Truth association uses only truth. The tracker never sees it.

## 4. Reporting rules

- Every table and figure says "simulated" and gives its denominator (frames, runs, seeds).
- Results are produced by one command from committed scenarios and seeds, and `results/summary.json` records the commit hash.
- Misses against targets in [02](02-requirements.md) are reported with the cause found, not tuned away. Parameters are tuned on seeds 0–4. The first held-out evaluation used seeds 100–109; because the class gate was added after seeing those results, the final configuration is reported on fresh seeds 200–209, and the 100–109 results are kept in `results/eval_seeds100-109_v1/`.

## 5. Continuous integration

GitHub Actions on Ubuntu:

1. `pip install -r requirements.txt` and `pytest`.
2. Regenerate `tl_params.h` and fail if it differs from the committed file.
3. Grep gate: fail on `malloc`, `free`, `calloc` or `realloc` in `firmware/core`.
4. `make host test`: C unit tests and golden vectors.
5. Install `gcc-arm-none-eabi` and `qemu-system-arm`, run `make target`, run QEMU on the `demo_turn_excerpt` vector, decode the output and compare it with the host telemetry.
6. Upload the size report and the summary figures as build artefacts.
