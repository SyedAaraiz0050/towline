# 04 — Signal processing design

## 1. Parameter derivation

| Parameter | Value | Derivation |
|---|---|---|
| Sound speed c | 1500 m/s | Nominal sea water |
| Elements N | 16 | Array gain 10·log₁₀16 ≈ 12 dB against spatially white noise |
| Spacing d | 0.5 m | Half a wavelength at the design frequency c/(2d) = 1500 Hz, so no grating lobes anywhere in the band |
| Sample rate fs | 8000 Hz | 2.7× the highest processed frequency; leaves room for an anti-alias filter roll-off |
| FFT length | 1024 (128 ms) | Δf = 7.8125 Hz; long enough to resolve harmonics, short enough that a turning vessel moves a source < 0.5° per frame |
| Hop | 512 (64 ms) | 50 % overlap with a Hann window gives near-constant weighting of every sample; 15.625 frames/s |
| Band | 300–1500 Hz → bins 39…192, K = 154 | Covers the fundamental and first harmonics of humpback song units while staying alias-free |
| Beams | 91, θ = 0°, 2°, …, 180° | Grid spacing is under a fifth of the narrowest beamwidth (≈ 9° at 1500 Hz); a parabolic fit recovers sub-grid bearing |
| Element shading | Hamming | Sidelobes ≈ −43 dB instead of −13 dB, so a loud ship does not create false peaks; costs ≈ 1.3 dB of array gain and widens the main lobe by ≈ 47 % |

Approximate −3 dB beamwidth at broadside with Hamming shading is 1.30·λ/(N·d): 47° at 300 Hz, 14° at 1000 Hz and 9° at 1500 Hz. Because power is summed across the band, the effective beam is set by where the source puts its energy. Beams widen towards endfire as 1/sin θ, so bearing accuracy is specified only for 20° ≤ θ ≤ 160°.

## 2. Simulator model

**Kinematics.** The vessel moves at constant speed on a heading schedule made of straight legs and constant-rate turns, integrated at 100 Hz and interpolated to audio sample times. Coordinates: x east, y north, heading ψ clockwise from north, unit forward vector u(ψ) = (sin ψ, cos ψ).

**Array.** Element n (0 = forward-most) sits at p_n(t) = p_vessel(t) − (L_tow + n·d)·u(ψ(t)), with a 100 m tow. The array is straight and aligned with the instantaneous heading (see scope limits in [01](01-project-definition.md)).

**Propagation.** For each element and each sample time t, the emission time solves τ = |s(t − τ) − p_n(t)| / c. Two fixed-point iterations converge to well under a microsecond because source speeds are ≪ c. The element receives g·w(t − τ), where w is the source waveform. This exact geometry includes the curvature of the wavefront and Doppler, so the beamformer's plane-wave model is tested rather than assumed.

**Fractional delay.** Source waveforms are generated at 8 kHz with content below 3.6 kHz, upsampled ×8 to 64 kHz with a polyphase anti-imaging filter, then read at t − τ by linear interpolation. At 1500 Hz and 64 kHz the interpolation error is below −40 dB.

**Sources.**

- *Humpback-like calls.* A song is a repeated phrase of 4–6 units. Each unit is a frequency-modulated tone whose fundamental starts between 300 and 700 Hz and ends 0.7–1.4× higher or lower, lasts 0.6–2.5 s, carries harmonics at relative amplitudes 1, 0.5 and 0.25 (dropped above 3.6 kHz), and has a tapered envelope. Units are separated by 0.4–2 s and phrases by 4–8 s. A user-supplied WAV may replace the synthetic call.
- *Ship.* Gaussian noise with a 1/f power spectrum, amplitude-modulated at an 8 Hz blade rate with 30 % depth, as cavitation noise is.
- *Ambient.* Independent per element (spatially white), Gaussian, 1/f power spectrum.

**Levels.** Each source is scaled so its in-band (300–1500 Hz) power at a hydrophone, while emitting, sits at the requested SNR relative to the in-band ambient power. Spreading loss is not modelled; SNR is the controlled variable.

**Quantisation.** The mix is scaled so ambient RMS is −40 dBFS (≈ 328 counts), rounded to int16 and clipped; the clip count goes into `meta.json`.

**Truth.** At each frame centre, the apparent cone angle from the array's centre element to the source's emission position, its side (sign of the cross product of u and the source direction; starboard positive), true bearing, and an `active` flag set when the source is emitting for at least half of the frame.

## 3. Beamformer

For frame f, channel n, samples x_n[i] (int16 / 32768), periodic Hann window w[i]:

  X_n[k] = Σᵢ w[i] · x_n[i] · e^(−j2πik/1024)

A plane wave from cone angle θ reaches element n later than element 0 by τ_n(θ) = n·d·cos θ / c, multiplying X_n[k] by e^(−j2πf_k τ_n). The beamformer undoes that delay for each steering angle:

  B(θ, k) = Σₙ aₙ · X_n[k] · e^(+j2πf_k·n·d·cos θ / c),  f_k = k·Δf

  P(θ) = Σₖ |B(θ, k)|² / (K · Σᵢ w[i]² · Σₙ aₙ²)

With that normalisation, spatially white noise of variance σ² gives E[P] = σ², so beam power is in dB relative to full-scale² and a frame of white noise sits at 10·log₁₀σ².

**Implementation notes shared by both languages.**

- Two real channels are transformed with one complex FFT: Z = FFT(x_a + j·x_b), then X_a[k] = (Z[k] + Z*[N−k])/2 and X_b[k] = (Z[k] − Z*[N−k])/(2j). Sixteen channels cost eight FFTs.
- Only the K in-band bins of each channel are kept (16 × 154 complex values), not the full spectra.
- In C, the steering phasor for element n is the n-th power of a per-(beam, bin) base phasor, generated by complex multiplication rather than 16 calls to `sinf`/`cosf`. Python uses the exact exponential, so the golden-vector tolerance also verifies that recurrence.

## 4. Detector

1. Convert P(θ) to dB.
2. Noise floor = lower quartile of the 91 beams (the 23rd smallest, sorted index 22). *Changed from the median after measurement:* low-frequency beams are tens of degrees wide, so a whale and a ship together lifted more than half the beams and the median sat about 4 dB above the true noise level, hiding the whale (see the decision log in [README](README.md)).
3. Candidates are interior local maxima (strictly greater than both neighbours) and endpoint maxima (greater than their one neighbour) whose excess over the floor is at least the threshold (default 3 dB).
4. Keep the 4 largest excesses.
5. Refine interior peaks with a parabola through the three dB values: δ = ½·(y₋ − y₊)/(y₋ − 2y₀ + y₊), θ̂ = θ₀ + 2°·δ, δ clamped to ±0.5.

**Why 3 dB.** Each beam's band power averages 154 bins, so in noise alone its dB value fluctuates by roughly ±0.4 dB. A 3 dB excess over the lower-quartile floor is many standard deviations above the noise (no noise-only detections were seen in 3 × 120 s of tuning runs), while a source of per-element SNR s produces about 10·log₁₀(1 + 16·s·0.74) dB at its peak (0.74 is the Hamming efficiency). The threshold is therefore reached near s = −11 dB. The SNR sweep in [08](08-verification-and-evaluation.md) measures where it actually lies.

## 5. Tonal/broadband feature

For each detection, the per-bin power of its grid beam, |B(θ₀, k)|², gives a beam spectrum. Spectral flatness = geometric mean / arithmetic mean over the 154 bins:

- Broadband noise: ≈ 0.56 (the value for exponentially distributed periodogram bins).
- A tonal call with harmonics at good SNR: well under 0.2.

The tracker smooths it per track and labels the track *tonal* or *broadband*. This separates the whale from the ship in the demo. It is not a species classifier, and at low SNR a whale beam is dominated by noise and reads as broadband; the evaluation reports the SNR at which the label becomes reliable.

## 6. Computational cost per frame

| Stage | Operation count | Notes |
|---|---|---|
| Window + 8 complex 1024-point FFTs | ≈ 8 × 5·N·log₂N ≈ 410 kFLOP | Radix-2 |
| Beamforming | 91 × 154 × 16 × (phasor update + complex MAC) ≈ 1.8 MFLOP | Dominant term |
| Detection, flatness | < 50 kFLOP | |
| **Total** | **≈ 2.3 MFLOP per 64 ms ≈ 36 MFLOP/s** | |

A 120 MHz Cortex-M4F has a single-precision FPU at roughly one operation per cycle in a well-scheduled loop, so this load is on the order of a third to a half of the processor. The estimate is checked with instruction counts under QEMU. Real margin can only be measured on silicon, and the README says so.
