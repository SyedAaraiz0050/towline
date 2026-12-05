"""Scenario + seed -> 16-channel int16 recording and per-frame ground truth.

Model and assumptions: ``docs/design/04-signal-processing-design.md`` section 2.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from . import __version__
from .config import DEFAULT, Config
from .geometry import MovingSource, Turn, VesselTrack, bearing_of, cone_side, emission_delay
from .sources import band_power, humpback_song, pink_noise, ship_noise

UPSAMPLE = 8
DELAY_DECIMATION = 16
AMBIENT_DBFS = -40.0


@dataclass
class Recording:
    samples: np.ndarray                     # (n_samples, n_elements) int16
    fs: int
    truth: dict[str, np.ndarray]            # one array per column, one row per processing frame
    meta: dict = field(default_factory=dict)

    @property
    def source_names(self) -> list[str]:
        return [s["name"] for s in self.meta.get("scenario", {}).get("sources", [])]


def load_scenario(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _jittered(scenario: dict, rng: np.random.Generator) -> dict:
    sc = copy.deepcopy(scenario)
    jit = sc.get("randomize", {})
    for src in sc["sources"]:
        src["bearing_deg"] = float(src["bearing_deg"] + rng.uniform(-1, 1) * jit.get("bearing_deg", 0.0))
        src["range_m"] = float(src["range_m"] * (1.0 + rng.uniform(-1, 1) * jit.get("range_frac", 0.0)))
    return sc


def simulate(scenario: dict, seed: int, cfg: Config = DEFAULT) -> Recording:
    arr, proc = cfg.array, cfg.proc
    fs = proc.fs_hz
    duration = float(scenario["duration_s"])
    n = int(round(duration * fs))
    t = np.arange(n) / fs

    seq = np.random.SeedSequence(seed)
    rng_ambient, rng_jitter, *rng_src = [np.random.default_rng(s) for s in seq.spawn(2 + len(scenario["sources"]))]
    sc = _jittered(scenario, rng_jitter)

    max_range = max((s["range_m"] for s in sc["sources"]), default=0.0)
    t_pad = max_range / arr.sound_speed_mps + 3.0

    v = sc["vessel"]
    vessel = VesselTrack(v["speed_mps"], v["heading_deg"],
                         [Turn(**tr) for tr in v.get("turns", [])],
                         t_start=-t_pad - 1.0, t_end=duration + 1.0)

    ambient = np.stack([pink_noise(n, rng_ambient, fs) for _ in range(arr.n_elements)], axis=1)
    noise_band = float(np.mean([band_power(ambient[:, e], fs, proc.f_lo_hz, proc.f_hi_hz)
                                for e in range(arr.n_elements)]))
    mix = ambient.copy()

    # Waveforms live on an emission-time axis starting at -t_pad.
    n_wave = int(round((duration + t_pad) * fs))
    source_models, source_info = [], []
    for spec, rng in zip(sc["sources"], rng_src):
        if spec["kind"] == "humpback":
            wave, active = humpback_song(duration + t_pad, fs, rng)
        elif spec["kind"] == "ship":
            wave, active = ship_noise(n_wave, fs, rng), np.ones(n_wave, dtype=bool)
        else:
            raise ValueError(f"unknown source kind {spec['kind']!r}")
        wave = wave[:n_wave]
        active = active[:n_wave]
        sig_band = band_power(wave[active], fs, proc.f_lo_hz, proc.f_hi_hz)
        gain = np.sqrt(10.0 ** (spec["snr_db"] / 10.0) * noise_band / sig_band)

        src = MovingSource.from_polar(spec["bearing_deg"], spec["range_m"], spec["course_deg"], spec["speed_mps"])
        w_up = resample_poly(gain * wave, UPSAMPLE, 1)
        t_up = -t_pad + np.arange(len(w_up)) / (fs * UPSAMPLE)
        # Delays change smoothly (metres per second against 1500 m/s), so solve them on a
        # 2 ms grid and interpolate; the interpolation error is far below a nanosecond.
        t_coarse = np.append(t[::DELAY_DECIMATION], t[-1])
        for e in range(arr.n_elements):
            p = vessel.element_position(t_coarse, e, arr)
            tau = np.interp(t, t_coarse, emission_delay(src, p, t_coarse, arr.sound_speed_mps))
            mix[:, e] += np.interp(t - tau, t_up, w_up, left=0.0, right=0.0)
        source_models.append((spec["name"], src, active))
        source_info.append({"name": spec["name"], "kind": spec["kind"], "gain": float(gain),
                            "snr_db": spec["snr_db"]})

    counts_per_unit = 10.0 ** (AMBIENT_DBFS / 20.0) * 32768.0 / float(np.std(ambient))
    scaled = np.rint(mix * counts_per_unit)
    clipped = int(np.count_nonzero(np.abs(scaled) > 32767))
    samples = np.clip(scaled, -32768, 32767).astype(np.int16)

    truth = _truth(vessel, source_models, n, t_pad, cfg)
    meta = {
        "towline_version": __version__,
        "seed": seed,
        "scenario": sc,
        "config": dataclasses.asdict(cfg),
        "adc_counts_per_unit": counts_per_unit,
        "clipped_samples": clipped,
        "noise_band_power": noise_band,
        "sources": source_info,
        "t_pad_s": t_pad,
    }
    return Recording(samples=samples, fs=fs, truth=truth, meta=meta)


def _truth(vessel: VesselTrack, sources, n_samples: int, t_pad: float, cfg: Config) -> dict[str, np.ndarray]:
    arr, proc = cfg.array, cfg.proc
    frames = np.arange(proc.frame_count(n_samples))
    t_c = proc.frame_centre_s(frames)
    heading_u = vessel.heading_unwrapped_at(t_c)
    pos = vessel.position(t_c)
    centre = vessel.point_behind(t_c, arr.centre_offset_m)
    truth = {
        "frame": frames,
        "t_s": t_c,
        "heading_deg": np.mod(heading_u, 360.0),
        "heading_unwrapped_deg": heading_u,
        "x_m": pos[:, 0],
        "y_m": pos[:, 1],
    }
    for name, src, active in sources:
        tau = emission_delay(src, centre, t_c, arr.sound_speed_mps)
        vec = src.position(t_c - tau) - centre
        cone, side = cone_side(heading_u, vec)
        # Fraction of each frame window during which the source was emitting.
        csum = np.concatenate([[0], np.cumsum(active)])
        start = frames * proc.hop + np.rint((t_pad - tau) * proc.fs_hz).astype(int)
        start = np.clip(start, 0, len(active))
        stop = np.clip(start + proc.nfft, 0, len(active))
        frac = (csum[stop] - csum[start]) / proc.nfft
        truth[f"{name}_cone_deg"] = cone
        truth[f"{name}_side"] = side
        truth[f"{name}_bearing_deg"] = bearing_of(vec)
        truth[f"{name}_range_m"] = np.linalg.norm(vec, axis=-1)
        truth[f"{name}_active"] = (frac >= 0.5).astype(int)
    return truth
