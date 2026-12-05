# Towline

**Passive towed-array sonar firmware: a 16-hydrophone line array finds a calling whale, tracks it through the gaps between calls, and works out which side of the vessel it is on. Written in C for a Cortex-M4F, run in an emulator, and checked frame by frame against an independent Python reference.**

▶ **[Watch the 3-minute narrated explainer](https://syedaaraiz.com/demos/towline-demo.mp4)** (plays in the browser; the 720p file is also in [`docs/media/towline-demo.mp4`](docs/media/towline-demo.mp4), and the full 1080p version is on the [latest release](https://github.com/SyedAaraiz0050/towline/releases/latest))

![Bearing-time record, true bearing after left/right resolution, and plan view for held-out seed 200](docs/media/demo_seed200.png)

*Held-out seed 200 (simulated). Left: beam power over time in cone angle, with the whale (orange, tonal) and the ship (blue, broadband) tracks. Middle: each contact has two candidate true bearings (grey) until the vessel's 45° turn at 60 s exposes the mirror image; both are then resolved to port. Right: plan view.*

All results here come from simulation. Design documents, including the requirements, the architecture and a decision log of every change made after measurement, are in [`docs/design/`](docs/design/README.md).

## What it does

```
16 hydrophones ──► Cortex-M4F firmware (C99) ───────────► serial link ──────► topside (Python)
 8 kHz, 16-bit     window + FFT                            RS-485 budget       decode telemetry
                   91-beam delay-and-sum, 300–1500 Hz      COBS + CRC-16       left/right resolver
                   detector + spectral flatness            2.5 kB/s used       bearing-time display
                   Kalman tracker (cone angle)                                 evaluation vs truth
```

- **Simulator.** Vessel and towed-array kinematics, moving sources, exact per-hydrophone propagation delay (including source motion), humpback-like song, ship cavitation noise, pink ambient noise and 16-bit quantisation. Seeded and reproducible.
- **Firmware core.** Portable C99 with no heap, no recursion and no I/O, built with `-Wall -Wextra -Wpedantic -Wconversion -Werror` for both the PC and the Cortex-M4F. Mirror beams (θ and 180° − θ) share one pass, which cut the work per frame by 33 %.
- **Topside.** Rebuilds beams and tracks from the telemetry alone, then resolves port or starboard by testing which candidate bearing stays still through a turn. It stitches a track that broke during a turn back onto its earlier history.

## Results (held-out seeds 200–209, simulated)

Parameters were tuned on seeds 0–4 only. A first held-out run on seeds 100–109 led to one design change (the class gate, below), so the final configuration is reported on fresh seeds 200–209.

| Scenario | Measure | Result |
|---|---|---|
| Demo: 45° turn, whale at −8 dB SNR plus a louder ship | Side resolved correctly | **20 / 20** (whale 10/10, ship 10/10), none wrong |
| | Decision time | median 6 s *before* the turn ends; worst 9.8 s after |
| | Whale track bearing error | median **0.35°**, 95th percentile 1.31° (median over runs; worst run 3.6°) |
| | Ship track bearing error | median 0.09°, 95th percentile 0.36° |
| | Whale calling frames covered by a confirmed track | 97.8 % |
| Straight course (no turn) | Side left unresolved, as it should be | **10 / 10** |
| Noise only, 10 × 120 s | False confirmed tracks | **0** (0.0002 false detections per frame) |
| Crossing: louder ship passes the whale | Whale track captured by the ship | 0 / 10 (3 / 10 before the class gate) |
| | Whale calling frames covered | 49 %: the whale is masked while the ship is near |

![Whale detection and bearing accuracy against SNR](docs/media/snr_sweep.png)

| Whale SNR per hydrophone | Detected per frame | Covered by a track | Bearing error, median | 95th percentile |
|---|---|---|---|---|
| −18 dB | 0 % | 0 % | – | – |
| −15 dB | 2 % | 0 % | – | – |
| −12 dB | 30 % | 80 % | 0.76° | 2.55° |
| −9 dB | 77 % | 98 % | 0.37° | 1.29° |
| −6 dB | 84 % | 98 % | 0.25° | 0.83° |
| −3 dB | 88 % | 98 % | 0.17° | 0.67° |

### Against the targets set before measurement

| ID | Target | Outcome |
|---|---|---|
| EVAL-1 | Bearing error at SNR ≥ −12 dB: median ≤ 1°, 95th percentile ≤ 3° | **Met on the median run** (0.76°, 2.55° at −12 dB); 2 of 10 runs at −12 dB exceed 3° |
| EVAL-2 | Detection in ≥ 90 % of calling frames at −12 dB | **Missed: 30 %.** Band-summed power dilutes a tonal call across 154 frequency bins, and the tapered start and end of each call fall below threshold. Track coverage is 80 % at −12 dB and 98 % at −9 dB. A narrowband (per-bin) detector is the next step |
| EVAL-3 | No false tracks in 10 noise-only runs | Met (0) |
| EVAL-4 | Correct side in ≥ 9 / 10 within 15 s of the turn ending | Met (10 / 10, worst 9.8 s) |
| EVAL-5 | C core equals the Python reference | Met (below) |

## Firmware on an emulated Cortex-M4F

| Quantity | Value | Budget (SAM E54-class part, enforced by the linker script) |
|---|---|---|
| Code | 13.1 KB | 1 MB flash |
| RAM, including 8 KB stack | 95.1 KB | 256 KB SRAM |
| Emulated instructions per 64 ms frame | 4.6 M typical, 4.67 M peak | ≈ 61 % of a 120 MHz core at one instruction per cycle |
| Telemetry | 2.55 kB/s, 0 decode errors | 11.5 kB/s at 115 200 baud |

QEMU counts instructions, not cycles, so these numbers are a lower bound on real load, not a real-time guarantee. Measuring cycles on a SAM E54 with the DWT counter would be the first hardware step.

**Equivalence.** The C core reproduces the Python reference on four golden cases and on the full 2,342-frame demo:
- beam power within 0.0002 dB;
- detection bearings within 0.011°;
- identical track IDs and decisions on every frame.

The Cortex-M4F build under QEMU produces the same telemetry as the PC build, to one LSB.

## How it is verified

| Layer | What runs |
|---|---|
| Python unit tests (28) | Geometry, plane-wave bearing accuracy, noise normalisation, detector, Kalman tracker, left/right resolver, simulator SNR and reproducibility, CRC, COBS, decoder under random bit errors |
| C unit tests | FFT against a direct DFT, CRC check value, COBS vectors and round trips, frame scheduling |
| Golden vectors | C host build compared with the Python reference: plane wave, demo excerpt, noise only, full crossing run |
| Target equivalence | Firmware under QEMU against the PC build, field by field |
| Evaluation | 100 runs over held-out seeds: scenario suite and SNR sweep |
| CI | All of the above on every push ([`ci.yml`](.github/workflows/ci.yml)), plus a generated-header freshness check and a no-heap check |

## Run it

Requirements: Python 3.10 or later, GCC, the Arm GNU Toolchain (`arm-none-eabi-gcc`) and QEMU (`qemu-system-arm`). On Windows, run `make` as `mingw32-make`.

```sh
pip install -r requirements.txt
python -m pytest                                                     # Python unit tests

python -m towline demo scenarios/demo_turn.json --seed 200 --out results/demo_turn_s200
                                                                      # simulate, process, metrics, figure

make -C firmware host test target                                    # PC runner, C unit tests, Cortex-M4F image
python -m towline.golden make && python -m towline.golden check --exe firmware/build/towline_host
python -m towline.qemu check                                         # QEMU vs PC build
python -m towline.qemu run results/demo_turn_s200                    # firmware in the loop on a recording

python -m towline.experiments --seeds 200-209                        # full evaluation (about 10 minutes)
```

## Repository layout

```
docs/design/     design documents: scope, requirements, architecture, DSP, tracking, firmware, protocol, verification
towline/         Python: simulator, reference chain, topside, telemetry, evaluation, figures, explainer video
firmware/core/   C99 core (towline.h, tl_*.c) and the generated tl_params.h
firmware/host/   PC runner and C unit tests
firmware/target/ Cortex-M4F startup, linker script, CMSDK UART, semihosting, SysTick
scenarios/       demo_turn, straight_course, noise_only, crossing
tests/           pytest suite
video/           narration script and scene schedule for the explainer
```

## Limitations

- The array is modelled as straight and aligned with the vessel during turns. Propagation is straight-line delay with no multipath, refraction or spreading loss, and ambient noise is spatially white.
- A conventional beamformer's low-frequency beams are tens of degrees wide. A louder ship within about 30° of the whale masks it.
- Below about −12 dB per hydrophone the whale is lost (see EVAL-2).
- The tonal/broadband label is a feature, not a species classifier.
- This is an independent simulation, not affiliated with any company's product.
