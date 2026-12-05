# 03 — System architecture

## Partition: wet end and dry end

A towed-array system has two computers separated by a long cable. The design puts each function where its inputs live and where the cable bandwidth allows.

| Function | Where | Reason |
|---|---|---|
| Sampling, beamforming, detection | Wet end (array processor, embedded C) | Needs all 16 raw channels. Raw data is 16 × 8000 × 2 B = 256 kB/s, which does not fit a 115 200 baud serial link; beam powers do. |
| Tracking in cone angle | Wet end | Small (8 tracks × 2 states), deterministic, and it lets the link carry tracks instead of every detection. |
| Left/right resolution, true bearing | Dry end (topside, Python) | Needs the vessel's heading history and benefits from a long time window and human review. |
| Display, logging, evaluation | Dry end | Needs a screen, disk and ground truth. |

```mermaid
flowchart LR
  subgraph SIM[Simulator - Python]
    SC[Scenario JSON + seed] --> KIN[Vessel, array and source kinematics]
    KIN --> PROP[Per-hydrophone delay and mixing]
    SRC[Call, ship and ambient generators] --> PROP
    PROP --> REC[(16-ch int16 WAV + truth.csv + meta.json)]
  end

  subgraph WET[Wet end - C core, host build or Cortex-M4F in QEMU]
    IN[Platform: sample input] --> FFT[Window + paired real FFTs]
    FFT --> BF[91-beam delay-and-sum, 300-1500 Hz]
    BF --> DET[Peak detection + flatness]
    DET --> TRK[Kalman tracker, cone angle]
    BF --> ENC[Telemetry encoder: COBS + CRC-16]
    TRK --> ENC
    ENC --> OUT[Platform: UART output]
  end

  subgraph DRY[Dry end - Python]
    DEC[Decoder] --> AMB[Left/right resolver]
    HDG[(Heading from truth.csv)] --> AMB
    DEC --> BTR[Bearing-time display]
    AMB --> BTR
    AMB --> EVAL[Evaluation against truth]
  end

  REC --> IN
  OUT --> DEC
  REC -. truth .-> EVAL
```

The Python reference implements the wet-end chain as well. It is the executable specification: the C core is tested against it, and the evaluation can run on either.

## Repository layout

```
eSonar Inc./                    repository root (published as "towline")
├── MD files/                   these design documents
├── README.md                   results-first summary
├── requirements.txt            numpy, scipy, matplotlib, pytest, imageio-ffmpeg
├── scenarios/                  demo_turn, straight_course, noise_only, crossing (JSON)
├── towline/                    Python package
│   ├── config.py               array/processing/tracker parameters (single source of truth)
│   ├── geometry.py             vessel track, array element positions, cone angle, side
│   ├── sources.py              call synthesis, ship noise, ambient noise, band power
│   ├── simulate.py             scenario → recording + truth
│   ├── recording.py            WAV and truth I/O
│   ├── beamform.py             frame spectra, steering, beam power, beam spectrum
│   ├── detect.py               peak picking, interpolation, flatness
│   ├── track.py                Kalman tracker and track management
│   ├── ambiguity.py            left/right resolver
│   ├── pipeline.py             recording → beams, detections, tracks
│   ├── evaluate.py             metrics against truth, Monte Carlo sweeps
│   ├── telemetry.py            COBS, CRC, message codecs, stream decoder
│   ├── plots.py                bearing-time record, track and truth figures, video frames
│   ├── codegen.py              writes firmware/core/include/tl_params.h from config.py
│   └── cli.py                  python -m towline <command>
├── tests/                      pytest suite
├── firmware/
│   ├── core/                   portable C99: tl_fft, tl_beam, tl_detect, tl_track, tl_proto
│   ├── host/                   PC runner and golden-vector test
│   ├── target/mps2_an386/      startup, linker script, CMSDK UART, semihosting, main
│   └── Makefile
├── results/                    generated outputs (git-ignored except published figures)
└── .github/workflows/ci.yml
```

## Interfaces

### Recording (simulator → processor)

| File | Content |
|---|---|
| `array.wav` | 16 channels, 8000 Hz, signed 16-bit PCM, channel 0 = forward-most hydrophone |
| `truth.csv` | One row per processing frame: `frame, t_s, heading_deg, x_m, y_m`, then per source `<name>_cone_deg, <name>_side, <name>_bearing_deg, <name>_active` |
| `meta.json` | Scenario, seed, configuration, ADC scale (counts per unit noise RMS), clip count, software version |

Truth is sampled at the *centre* of each processing frame, so frame `f` truth corresponds to samples `[512f, 512f + 1024)`.

### Processor outputs

| Output | Python | C host |
|---|---|---|
| Beam power, dB, frames × 91 | `beams.npy` (float32) | `beams.f32` (raw little-endian float32) |
| Detections | `detections.csv`: `frame, theta_deg, excess_db, flatness` | same CSV |
| Tracks per frame | `tracks.csv`: `frame, id, status, theta_deg, rate_dps, sigma_deg, flatness` | same CSV |
| Telemetry | — | `telemetry.bin` (host) or UART capture (QEMU) |

### Configuration

`towline/config.py` holds every parameter in frozen dataclasses. `towline/codegen.py` generates `firmware/core/include/tl_params.h` from it, and a test fails if the committed header is stale. The firmware therefore cannot drift from the reference on a constant such as the band edges or the gate size.

## Key design decisions

| Decision | Alternatives considered | Reason |
|---|---|---|
| Frequency-domain conventional beamformer | Time-domain delay-and-sum; adaptive (MVDR) | Fractional delays are exact in frequency; cost scales with in-band bins only; MVDR needs covariance inversion and is fragile with few snapshots. Conventional is the honest baseline. |
| Track in cone angle on the wet end, resolve side topside | Track in true bearing on the wet end | Cone angle is what the array measures; keeping side resolution topside avoids sending heading down the cable and keeps the wet end stateless about vessel motion. |
| Cortex-M4F (SAM E54 class) as the target budget | Cortex-M0+ (SAM L21 class) | 16-channel beamforming needs about 30 MFLOP/s (see [06](06-firmware-design.md)). An M0+ has no FPU and 40 KB RAM. In a real product an M0+ class part would suit a low-power per-element digitiser node; this is noted as future work. |
| Float32 processing, int16 samples | Q15 fixed point throughout | The M4F has a single-precision FPU, so float is faster to write and verify; samples stay int16 as an ADC delivers them. |
| Python reference as test oracle | Write C only | An independent, readable implementation catches C indexing and scaling errors that self-consistency tests miss. |
| QEMU `mps2-an386` | Renode, vendor simulator | Free, scriptable in CI, has a Cortex-M4 with FPU, UART and semihosting. |
| Synthetic calls by default, optional real WAV | Real recordings only | Synthetic calls are licence-free and seed-reproducible in CI; a user-supplied recording can replace the call source. |
