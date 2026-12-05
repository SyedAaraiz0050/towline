# 01 — Project definition

## The engineering question

Can a small embedded processor listening through a towed line of hydrophones report *where* a calling whale is, keep a stable track on it through the gaps between calls, ignore a louder passing ship, and work out which side of the array the whale is on — with every number checked against ground truth?

## Why this problem

Passive acoustic monitoring of marine mammals uses arrays of hydrophones and beamforming to estimate the direction of calls. A towed line array is the cheapest way to get a long aperture behind a vessel, and it has three classic difficulties that make a good engineering exercise:

1. **Direction finding.** A single hydrophone hears a call but cannot tell where it came from. Sixteen hydrophones with known spacing can, by finding the steering direction at which their signals add coherently.
2. **Intermittent targets.** A whale calls in units a few seconds long, separated by silences. A tracker must coast through the silences without losing the track or inventing new ones.
3. **Left/right ambiguity.** A straight line array is symmetric about its own axis, so a source 40° to port looks identical to one 40° to starboard. Operators resolve this by turning the vessel: the real contact stays put in true bearing while its mirror image jumps.

All three map cleanly onto code that is either embedded (direction finding, detection, tracking — run every 64 ms on the array processor) or topside (ambiguity resolution and display — need the vessel's heading history and a screen).

## What one cycle looks like

1. Sixteen hydrophones are sampled at 8 kHz. Every 64 ms the firmware takes the latest 1024 samples per channel.
2. It transforms each channel to the frequency domain, steers 91 beams from 0° to 180°, and sums beam power over 300–1500 Hz.
3. It finds beams that stand above the noise floor, refines each peak to sub-beam accuracy and measures how tonal the beam's spectrum is.
4. A Kalman tracker associates these detections with existing tracks, starts new tentative tracks and drops stale ones.
5. The firmware packs the beam powers and track list into framed, CRC-checked messages and writes them to a UART.
6. Topside, a decoder rebuilds the bearing-time record. Using the vessel heading, it tests each track's two possible true bearings and declares the side once a turn makes one hypothesis inconsistent.

## Scope

**In scope**

- Physics-based multichannel simulator: vessel and towed-array kinematics, moving sources, exact per-hydrophone propagation delay, synthetic humpback-like calls, broadband ship noise, ambient noise, 16-bit quantisation, seeded and reproducible.
- Python reference implementation of the full processing chain, used as the specification and the test oracle.
- Portable C99 core implementing the embedded chain (beamformer, detector, tracker, telemetry encoder) with no dynamic memory.
- A Cortex-M4F firmware build of that core, run under QEMU, reading samples via semihosting and writing telemetry to an emulated UART, constrained by the linker to a real microcontroller's memory sizes.
- Topside decoder, left/right resolver and bearing-time display, plus a recorded demo.
- Quantitative evaluation over a scenario suite and Monte Carlo seeds.

**Out of scope (stated so nobody assumes otherwise)**

- Real hardware, real ADCs and DMA timing. The platform layer is written so they can be added; cycle-accurate timing claims are not made.
- Array shape estimation during turns. The array is modelled as straight and aligned with the vessel's heading at every instant. A real array lags and bends in a turn.
- Underwater propagation beyond straight-line delay: no multipath, refraction, absorption or spreading loss. Source levels are set directly as SNR at the hydrophone.
- Range estimation, species classification and narrowband (LOFAR/DEMON) processing. The tonal/broadband flag is a feature, not a species claim.
- Directional (non-white) ambient noise and tow-vessel self-noise.

## Assumptions

| Assumption | Value | Consequence if wrong |
|---|---|---|
| Sound speed | 1500 m/s, constant | Bearing bias proportional to the error in c; a configuration parameter |
| Array | 16 elements, 0.5 m spacing, 7.5 m aperture, straight | Design frequency 1500 Hz; bent array smears beams during turns |
| Heading | Known exactly at each frame | Real compass noise adds directly to true-bearing error |
| Ambient noise | Spatially white, Gaussian, pink spectral slope | Directional noise would raise the beam noise floor in some directions |
| Sources | Far-field (range ≫ 37 m) | Simulator uses exact geometry anyway, so this is verified, not assumed |

## Definition of done

1. One command reproduces every figure and table from a seed.
2. The C core reproduces the Python reference on golden vectors within the tolerances in [08](08-verification-and-evaluation.md).
3. The same C core, built for Cortex-M4F, runs in QEMU within a 256 KB RAM / 1 MB flash budget and emits telemetry that the topside decodes.
4. The demo scenario shows the whale tracked through call gaps, the ship tracked separately, and the mirror bearing rejected after the turn.
5. The README reports measured accuracy with its denominator and lists the limitations above.
