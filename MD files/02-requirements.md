# 02 — Requirements

Each requirement has an ID, a statement and the check that closes it. "Target" values are engineering estimates set before measurement. If a measured value misses a target, the README reports the miss and its cause rather than changing the target.

## Simulation (SIM)

| ID | Requirement | Check |
|---|---|---|
| SIM-1 | Generate 16-channel, 8 kHz, signed 16-bit recordings from a JSON scenario and an integer seed. Same scenario + seed ⇒ byte-identical output. | Test hashes two runs |
| SIM-2 | Model vessel position and heading (straight legs and constant-rate turns), a straight array towed behind the vessel, and sources moving at constant velocity. | Geometry unit tests |
| SIM-3 | Apply the exact time-varying propagation delay from each source position to each hydrophone position with fractional-sample accuracy. | Plane-wave test: measured inter-element phase matches theory within 0.5° at 1 kHz |
| SIM-4 | Provide humpback-like tonal calls with gaps, broadband ship noise and pink ambient noise, each scaled to a requested in-band SNR. | Measured in-band SNR within ±0.5 dB of requested |
| SIM-5 | Record per-frame ground truth: vessel heading, each source's cone angle, side and true bearing, and whether it is emitting. | Truth file schema test |
| SIM-6 | Count and report samples clipped by 16-bit quantisation. | Clip counter in run metadata |

## Processing (PROC) — both Python reference and C core

| ID | Requirement | Check |
|---|---|---|
| PROC-1 | Every 512 samples (64 ms), process the latest 1024 samples per channel. | Frame count = ⌊(L − 1024)/512⌋ + 1 |
| PROC-2 | Produce 91 conventional beams from 0° to 180° in 2° steps over 300–1500 Hz, in dB relative to full-scale², normalised so white noise of variance σ² reads 10·log₁₀σ². | Single plane wave peaks at the correct beam; white noise reads 10·log₁₀σ² ± 0.5 dB |
| PROC-3 | Detect up to 4 peaks per frame that exceed the lower-quartile beam power by a threshold (default 3 dB) and refine each to sub-beam bearing. | Unit tests; bearing error on noiseless plane wave ≤ 0.2° for 20° ≤ θ ≤ 160° |
| PROC-4 | Report spectral flatness of the beam at each detection. | Tonal input < 0.2, white noise 0.5–0.6 |
| PROC-5 | Maintain up to 8 tracks with a constant-velocity Kalman filter, gated nearest-neighbour association, M-of-N confirmation and time-based deletion. | Tracker unit tests (see [05](05-tracking-and-ambiguity.md)) |
| PROC-6 | Track the demo whale through call gaps of up to 10 s without breaking the track. | Demo scenario: one confirmed whale track for the whole calling period |

## Topside (TOP)

| ID | Requirement | Check |
|---|---|---|
| TOP-1 | Decode the telemetry stream, rejecting corrupted frames without losing synchronisation. | Fuzz test: random bit flips ⇒ only CRC rejections, no crashes, resync on next frame |
| TOP-2 | Resolve each confirmed track's side once the heading has changed by ≥ 20° within the analysis window, and show both candidate bearings until then. | Demo scenario resolves correctly; straight-course scenario never resolves |
| TOP-3 | Render the bearing-time record with track overlay and a true-bearing panel, live from a stream or from a file. | Demo video |

## Embedded (EMB)

| ID | Requirement | Check |
|---|---|---|
| EMB-1 | C99, no heap allocation, no recursion, no variable-length arrays; all buffers sized at compile time. | Build flags; `grep` gate for `malloc`/`free` in CI |
| EMB-2 | Fit a Cortex-M4F target budget: ≤ 256 KB RAM, ≤ 1 MB flash, enforced by the linker script. | Build fails if exceeded; map-file report in README |
| EMB-3 | Builds warning-free with `-Wall -Wextra -Wpedantic -Wconversion -Werror` for host and target. | CI |
| EMB-4 | Hardware access only through a platform layer (sample input, serial output, time). | Code review: core has no register addresses |
| EMB-5 | Report the emulated instruction count per frame and the static memory map. Do not claim real-time margin on silicon. | README states "instructions under QEMU, not cycles" |

## Telemetry (TEL)

| ID | Requirement | Check |
|---|---|---|
| TEL-1 | COBS framing with a zero delimiter, CRC-16/CCITT-FALSE over each payload, versioned header with sequence number. | CRC check value `0x29B1` for "123456789"; COBS round-trip property test |
| TEL-2 | Whole stream fits a 115 200 baud RS-485 link with ≥ 50 % margin. | Measured bytes/s in demo ≤ 5.7 kB/s |

## Evaluation targets (EVAL)

| ID | Target | Measured over |
|---|---|---|
| EVAL-1 | Whale cone-angle error: median ≤ 1°, 95th percentile ≤ 3° for 20° ≤ θ ≤ 160° at SNR ≥ −12 dB | Frames where the whale is emitting and a confirmed track is assigned |
| EVAL-2 | Per-frame detection probability ≥ 0.9 at SNR −12 dB | SNR sweep, 10 seeds per point |
| EVAL-3 | No confirmed false tracks in 10 noise-only runs of 120 s | Noise-only scenario |
| EVAL-4 | Correct side chosen in ≥ 9 of 10 seeds, within 15 s of the end of the turn | Demo scenario, 10 seeds |
| EVAL-5 | C core matches Python: beam power within 0.05 dB, detection bearings within 0.05°, identical track IDs and statuses | Golden vectors |
