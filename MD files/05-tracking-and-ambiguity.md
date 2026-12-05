# 05 — Tracking and left/right ambiguity

## 1. Tracker (wet end, Python reference and C core)

### State model

Each track estimates cone angle and its rate, x = [θ, θ̇] in degrees and degrees per second, with a constant-velocity model and dt = 0.064 s:

  F = [[1, dt], [0, 1]],  Q = q·[[dt³/3, dt²/2], [dt²/2, dt]],  H = [1, 0],  R = σ_m²

| Parameter | Default | Reason |
|---|---|---|
| q | 0.25 deg²/s³ | Planned at 4. Measured on tuning seeds: at 4 the rate estimate swung ±2°/s on measurement noise, so a track coasting through a silent gap drifted 5° and the next call spawned a duplicate. At 0.25 the ship is still followed through the 3°/s turn with a 95th-percentile error of 1.1° |
| σ_m | 1.5° | Typical peak-bearing scatter at moderate SNR; evaluation measures the real value |
| Initial P | diag(σ_m², 3²) | The first detection fixes θ; the rate is unknown but bounded by turn rates |
| Statistical gate | d² = ν²/S ≤ 9 | 3σ in one dimension |
| Absolute gate | \|ν\| ≤ 10° | A coasting track's covariance grows without bound; this cap stops a stale whale track from stealing the ship's detections. Whale detections have σ ≈ 1.6° and a 95th percentile of 3.3° (measured), so 10° rarely rejects a true return |
| Spawn exclusion | 12° from any existing track | About one beamwidth at 1 kHz: two sources closer than this are not separately resolvable anyway. Planned at 6°, which let the first, noisy return after a long silence start a duplicate |
| Confirmation | 6 hits in the last 10 frames | A call unit lasts ≥ 0.6 s ≈ 9 frames, so a unit can confirm a track by itself |
| Tentative deletion | Not confirmed within 10 frames, or 5 misses in a row | Noise spikes die fast |
| Confirmed deletion | No update for 10 s (156 frames) | Coasts through gaps between phrases |
| Capacity | 8 tracks; new tracks are refused when full | Fixed memory |
| Flatness smoothing | EMA, α = 0.1, on each hit; *tonal* if < 0.35 | See [04 §5](04-signal-processing-design.md) |
| Class gate | A confirmed tonal track (EMA < 0.35) rejects detections with flatness > 0.45; a confirmed broadband track (EMA > 0.45) rejects detections with flatness < 0.25 | Added after evaluation: in the `crossing` scenario the whale's track was captured by the louder ship in 3 of 10 held-out runs. Whale detections measure ≈ 0.2, ship detections ≈ 0.5, so the class separates them. Tuned on seeds 0–4 (swaps 3 → 1, demo and SNR-sweep results unchanged) |

θ is clamped to [0°, 180°] after each update.

### Per-frame order of operations

The order is fixed so the C core and the Python reference make identical decisions:

1. Predict every track, in storage order.
2. Form all (track, detection) pairs that pass both gates and the class gate. Sort by d², then track ID, then detection index. Assign greedily, skipping any track or detection already used.
3. Update assigned tracks: Kalman update, hit history `hits = (hits << 1) | 1`, reset miss counter, update flatness EMA. Unassigned tracks: `hits <<= 1`, increment miss counter.
4. Apply confirmation and deletion rules, then compact the track array, keeping order.
5. For each unassigned detection, in descending order of excess, start a tentative track with the next ID if there is capacity and it is not within 6° of any track.

### Output per frame

`id, status (tentative | confirmed), theta_deg, rate_dps, sigma_deg = √P₁₁, flatness_ema, hits, age_frames`, for every live track.

## 2. Left/right resolver (dry end, Python)

### Geometry

A line array measures cone angle θ only. A track therefore has two candidate true bearings:

  β₊ = ψ + θ (starboard),  β₋ = ψ − θ (port)

On a straight course both are equally consistent. When the vessel turns by Δψ, the real contact's true bearing barely changes, because it depends on where the source is, not on where the bow points. The mirror's bearing moves by about 2·Δψ. A 45° turn therefore moves the ghost about 90° while the real track stays put.

### Decision rule

For each confirmed track, every frame:

1. Take the last 30 s of frames in which the track was updated (not coasting), with the vessel heading at each.
2. Proceed only if the heading span in that window is ≥ 20° and the track was updated in at least 15 % of the window's frames. (Planned at 40 %: a whale that calls 38 % of the time, detected in 76 % of those frames, is updated in only about 29 % of frames and was never evaluated.)
3. For each side s ∈ {+1, −1}, unwrap β_s(t) and fit a straight line in time by least squares. A straight line allows for a slowly moving source and for the bearing drift caused by the vessel's own translation. Let r_s be the RMS residual.
4. Declare side s* = argmin r_s when min r ≤ 4° and max r / min r ≥ 3.
5. Latch the decision. A later turn may overturn it only by satisfying the same test for the other side; any flip is logged.

Until a track is resolved, the display draws both candidate bearings, the mirror one dashed.

### Track stitching

A whale that is silent during a turn breaks its wet-end track: its cone angle moves at the turn rate (≈ 3°/s) while the tracker coasts at the old rate, so the next call lands outside the gate and starts a new track. The wet end cannot predict this motion, because whether θ grows or shrinks depends on the side, which is the unknown.

The resolver therefore keeps each ended track's history for 30 s. When a confirmed track is updated and has no parent yet, it is compared with the retired tracks, newest first. For each side s, the new track's candidate true bearing ψ + s·θ is compared with the old track's ψ + s·θ at its last update. If they agree within 5° for a side (and that side is not contradicted by an existing decision), the new track takes over the old history; if the old track was resolved, the side is inherited and marked "inherited". Across a turn only the real side lines up, so the joined history spans the turn and the normal rule can resolve it.

## 3. Known limitations

- Two sources crossing in cone angle can swap identities when their beams merge. The `crossing` scenario measures how often this happens; the tracker makes no attempt to prevent it beyond using the rate estimate.
- Near endfire (θ < 20° or > 160°) beams are wide and bearings coarse. Tracks there are kept but excluded from the accuracy targets.
- The resolver needs a turn. On a straight course a track stays unresolved by design; the `straight_course` scenario checks that it never resolves by chance.
