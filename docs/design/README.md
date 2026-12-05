# Towline — design documents

Towline is a passive towed-array sonar processor. A simulated line of 16 hydrophones is towed behind a vessel. Embedded C firmware turns the raw multichannel samples into bearings, detections and tracks, and streams them over a serial link. A topside Python application resolves which side of the array each contact is on and draws the bearing-time display.

The project is an independent simulation. Its parameters are derived from first principles in these documents, not from any company's product.

## Reading order

| # | Document | Answers |
|---|---|---|
| 01 | [Project definition](01-project-definition.md) | What problem, what is in and out of scope, what "done" means |
| 02 | [Requirements](02-requirements.md) | Numbered, testable requirements and their acceptance checks |
| 03 | [System architecture](03-system-architecture.md) | Wet-end/dry-end partition, data flow, repository layout, interfaces |
| 04 | [Signal processing design](04-signal-processing-design.md) | Simulator physics, beamformer, detector, classifier, parameter derivations |
| 05 | [Tracking and left/right ambiguity](05-tracking-and-ambiguity.md) | Kalman tracker, track management, resolving the mirror bearing with a turn |
| 06 | [Firmware design](06-firmware-design.md) | C library, memory and compute budgets, QEMU target, platform layer |
| 07 | [Telemetry protocol](07-telemetry-protocol.md) | Wire format, framing, CRC, bandwidth budget |
| 08 | [Verification and evaluation](08-verification-and-evaluation.md) | Test layers, golden vectors, metrics, scenario suite, CI |
| 09 | [Risks and claims](09-risks-and-claims.md) | What could go wrong, how it was handled, and what the results do and do not claim |

## Status

| Phase | Scope | State |
|---|---|---|
| 0 | Design documents | Done |
| 1 | Python reference: simulator, beamformer, detector, tracker, ambiguity, evaluation | Done (tuned on seeds 0–4) |
| 2 | Portable C core with golden-vector tests on the host | Done: matches reference on all golden cases and the full 150 s demo |
| 3 | Cortex-M4 build running in QEMU, telemetry over emulated UART | Done: 13.1 KB code, 95.1 KB RAM, 4.6 M instructions/frame |
| 4 | Topside decoder and replay display | Done: topside rebuilds tracks and sides from firmware telemetry alone |
| 5 | Evaluation sweeps, demo video, README, CI | Done: held-out results on seeds 200–209, narrated explainer, CI workflow |

## Conventions used throughout

- **Cone angle θ**: angle between the array's forward axis and the direction to the source, 0° = forward endfire (towards the tow vessel), 90° = broadside, 180° = aft endfire. A straight line array measures only this angle.
- **Heading ψ** and **true bearing β**: degrees clockwise from north. A source on the starboard side has β = ψ + θ; on the port side β = ψ − θ.
- **SNR**: per-hydrophone signal-to-noise ratio in the 300–1500 Hz processing band, in dB, measured while the source is emitting.
- Every result Towline reports is from simulation and is labelled as such.

## Decision log

Changes made after measurement, with the evidence. Tuning used seeds 0–4 only. The first held-out run used seeds 100–109; final results use fresh seeds 200–209.

| Date | Change | Evidence |
|---|---|---|
| 2026-12-05 | Noise floor: median → lower quartile of beam powers | With whale and ship present, the median sat ≈ 4 dB above the noise level seen in the aft beams; the whale (≈ 4.4 dB excess alone) was never confirmed |
| 2026-12-05 | Tracker q: 4 → 0.25 deg²/s³ | Rate estimate swung ±2°/s on noise; coasting tracks drifted ≈ 5° in an 8.9 s silence and spawned duplicates. At 0.25 the ship's 95th-percentile error through the turn is 1.1° |
| 2026-12-05 | Absolute gate 8° → 10°; spawn exclusion 6° → 12° | After a long coast the first noisy return pulled the track 5° and the next return (8.7° away) spawned a duplicate |
| 2026-12-05 | Resolver minimum update fraction 40 % → 15 % | Whale calls ≈ 38 % of the time and is detected in ≈ 76 % of those frames, about 29 % overall, so it was never evaluated |
| 2026-12-05 | Added track stitching on the dry end | Whale tracks broke during the turn on 3 of 5 seeds; one seed ended unresolved. With stitching all 5 resolve correctly |
| 2026-12-05 | Beamformer computes mirror beams (θ, 180° − θ) in one pass | QEMU measured 6.9 M instructions per 64 ms frame (≈ 108 M/s, ≈ 90 % of a 120 MHz M4F at CPI 1). Conjugate-pair sharing cut it to 4.6 M (−33 %) with golden vectors unchanged |
| 2026-12-05 | Golden comparison runs in Python rather than in C | Python already parses every output format; the C host runner only has to write files, which keeps test code out of the firmware |
| 2026-12-05 | Detection threshold kept at 3 dB | Tuning seeds 0–4, 5 × 120 s of noise: largest noise peak 2.89 dB above the floor. 2.5 dB adds ≈ 0.001 false detections per frame for +3–5 points of detection; 1.5 dB fragments whale tracks and left 3 of 5 sides unresolved |
| 2026-12-05 | Tracker class gate (tonal vs broadband) | First held-out run (seeds 100–109): in `crossing`, the whale track was captured by the ship in 3 of 10 runs. Tuned on seeds 0–4 (swaps 3 → 1, no change elsewhere); final results reported on fresh seeds 200–209 |
| 2026-12-05 | Project folder named `eSonar Inc` (no trailing dot) | Windows strips a trailing dot from paths, so Python could not import from `eSonar Inc.` |
