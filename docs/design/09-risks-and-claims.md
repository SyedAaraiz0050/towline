# 09 — Risks and claims

## Risks and how they turned out

| Risk | Mitigation | Outcome |
|---|---|---|
| C and Python diverge on edge decisions (threshold, gates) | Fixed order of tracker operations ([05 §1](05-tracking-and-ambiguity.md)); comparison that tolerates borderline detections; `-ffp-contract=off` on both builds | No divergence: identical track decisions on every frame of all golden cases and the full demo |
| QEMU semihosting or UART behaves differently on Windows | A minimal image validated first; CI on Linux as the reference | The firmware ran first time on both. QEMU output equals the PC build to one LSB |
| Results look tuned to the demo | Tune on seeds 0–4, report on unseen seeds; publish failures and the `crossing` case | Kept: the class gate was added after the first held-out run, so final results come from a fresh seed set (200–209) |
| Cortex-M4F too slow for 16-channel beamforming | Measure under QEMU before optimising | It was: 6.9 M instructions per frame, about 90 % of the processor. Sharing work between mirror beams cut that to 4.6 M |
| Wide low-frequency beams let a loud ship mask the whale | Sources placed 60° apart in the demo; a crossing scenario to measure it | Confirmed in `crossing`. Documented as a limitation |

## What the results claim

**Claimed:**
- simulated accuracy, with denominators;
- C core equivalent to the Python reference within stated tolerances;
- fits a 256 KB RAM / 1 MB flash Cortex-M4F budget at link time;
- runs under QEMU at a measured number of instructions per frame.

**Not claimed:**
- real-time performance on silicon;
- performance in real ocean conditions;
- species identification;
- any relationship to a commercial product.
