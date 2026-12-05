# 09 — Delivery plan

## Phases

| Phase | Deliverable | Exit criterion | Est. |
|---|---|---|---|
| 0 | Design documents (this folder) | Reviewed; parameters and interfaces frozen | 0.5 day |
| 1 | Python reference: config, geometry, sources, simulator, beamformer, detector, tracker, resolver, pipeline, first figures | Unit tests pass; demo scenario shows whale and ship tracks and a correct side decision | 1.5 days |
| 2 | C core on host: FFT, beamformer, detector, tracker, protocol; golden vectors | EVAL-5 tolerances met on all three cases | 1.5 days |
| 3 | Cortex-M4F image in QEMU: startup, linker script, UART, semihosting, SysTick | Same telemetry as host; size report within budget; instruction count per frame recorded | 1 day |
| 4 | Topside decoder, live and replay bearing-time display | Display runs from QEMU output; fuzz test passes | 0.5 day |
| 5 | Evaluation sweeps, demo video, README, CI | One command reproduces everything; CI green | 1 day |

Total ≈ 6 working days. Phase 1 needs only Python; phase 2 needs GCC; phase 3 needs the Arm GNU Toolchain and QEMU.

## Demo video (≈ 60 s)

| Time | Shot | Point made |
|---|---|---|
| 0–8 s | Plan view: vessel, towed array, whale and ship positions | The setup and the question |
| 8–25 s | Live bearing-time record from QEMU telemetry; whale calls appear as an intermittent trace, the ship as a steady one | Beamforming separates two sources; the whale track coasts through gaps |
| 25–40 s | Vessel turns; true-bearing panel shows the ghost swinging away while the real bearing holds; side label switches from "?" to "PORT" | Left/right ambiguity resolved by manoeuvre |
| 40–50 s | Terminal: `make target`, size report, QEMU run, decoder statistics | It is firmware in a memory budget, not just a notebook |
| 50–60 s | Results table: accuracy, detection curve, side-resolution score, all marked "simulated" | Measured, with denominators |

## Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| C and Python diverge in edge decisions (threshold, gate) | Medium | Golden tests flap | Fixed ordering rules ([05 §1](05-tracking-and-ambiguity.md)); borderline-aware comparison; `-ffp-contract=off` |
| QEMU on Windows: semihosting or UART quirks | Medium | Phase 3 slips | Validate a "hello UART + semihost read" image first; CI on Linux as reference |
| Demo scenario looks tuned to succeed | Medium | Credibility | Tune on seeds 0–4, report on 100–109; publish failures and the `crossing` case |
| Low-frequency beams too wide for clean separation of the two sources | Low | Messy display | Band and shading are configurable; sources placed 60° apart in the demo |
| Schedule overrun | Medium | Late follow-up | Cut list below |

## Cut list (in order, if time runs short)

1. `crossing` scenario.
2. Track handover between deleted and new tracks.
3. Live streaming display (keep file replay).
4. STATUS message instruction counts (keep the size report).

Never cut: golden-vector equivalence, the QEMU run, the honesty labels, or the README limitations section.

## What the README will and will not claim

**Will:** simulated accuracy with denominators; C core equivalent to reference within stated tolerances; fits a 256 KB / 1 MB Cortex-M4F budget at link time; runs under QEMU at a measured instruction count per frame.

**Will not:** real-time performance on silicon, performance in real ocean conditions, species identification, or any relationship to a commercial product.
