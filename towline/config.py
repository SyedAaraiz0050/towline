"""Every tunable parameter of the system, in one place.

The firmware header ``firmware/core/include/tl_params.h`` is generated from these
values by ``towline.codegen`` so the C core cannot drift from the reference.
Derivations are in ``docs/design/04-signal-processing-design.md``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class ArrayConfig:
    n_elements: int = 16
    spacing_m: float = 0.5
    tow_length_m: float = 100.0
    sound_speed_mps: float = 1500.0

    @property
    def centre_offset_m(self) -> float:
        """Distance from the vessel reference point to the array's acoustic centre."""
        return self.tow_length_m + 0.5 * (self.n_elements - 1) * self.spacing_m


@dataclass(frozen=True)
class ProcessingConfig:
    fs_hz: int = 8000
    nfft: int = 1024
    hop: int = 512
    f_lo_hz: float = 300.0
    f_hi_hz: float = 1500.0
    n_beams: int = 91
    theta_step_deg: float = 2.0
    detect_threshold_db: float = 3.0
    floor_quantile: float = 0.25
    max_detections: int = 4

    @property
    def df_hz(self) -> float:
        return self.fs_hz / self.nfft

    @property
    def bin_lo(self) -> int:
        return math.ceil(self.f_lo_hz / self.df_hz - 1e-9)

    @property
    def bin_hi(self) -> int:
        return math.floor(self.f_hi_hz / self.df_hz + 1e-9)

    @property
    def n_bins(self) -> int:
        return self.bin_hi - self.bin_lo + 1

    @property
    def dt_s(self) -> float:
        return self.hop / self.fs_hz

    @property
    def thetas_deg(self) -> np.ndarray:
        return np.arange(self.n_beams) * self.theta_step_deg

    @property
    def floor_rank(self) -> int:
        """Index into the ascending-sorted beam powers used as the noise floor."""
        return int((self.n_beams - 1) * self.floor_quantile)

    def frame_count(self, n_samples: int) -> int:
        if n_samples < self.nfft:
            return 0
        return (n_samples - self.nfft) // self.hop + 1

    def frame_centre_s(self, frame: np.ndarray | int) -> np.ndarray:
        return (np.asarray(frame) * self.hop + self.nfft / 2) / self.fs_hz


@dataclass(frozen=True)
class TrackerConfig:
    q_deg2_per_s3: float = 0.25
    sigma_meas_deg: float = 1.5
    init_rate_sigma_dps: float = 3.0
    gate_d2: float = 9.0
    gate_abs_deg: float = 10.0
    spawn_exclusion_deg: float = 12.0
    confirm_hits: int = 6
    confirm_window: int = 10
    tentative_max_misses: int = 5
    confirmed_coast_s: float = 10.0
    max_tracks: int = 8
    flatness_alpha: float = 0.1
    tonal_threshold: float = 0.35
    # Class gate: a confirmed track only accepts detections of a compatible spectral class.
    class_gate: bool = True
    broadband_track_min: float = 0.45     # track flatness EMA above this = broadband track
    det_broadband_min: float = 0.45       # detection flatness above this = clearly broadband
    det_tonal_max: float = 0.25           # detection flatness below this = clearly tonal


@dataclass(frozen=True)
class ResolverConfig:
    window_s: float = 30.0
    min_heading_span_deg: float = 20.0
    min_update_fraction: float = 0.15
    max_rms_deg: float = 4.0
    min_rms_ratio: float = 3.0
    handover_s: float = 30.0
    handover_deg: float = 5.0


@dataclass(frozen=True)
class Config:
    array: ArrayConfig = field(default_factory=ArrayConfig)
    proc: ProcessingConfig = field(default_factory=ProcessingConfig)
    tracker: TrackerConfig = field(default_factory=TrackerConfig)
    resolver: ResolverConfig = field(default_factory=ResolverConfig)


DEFAULT = Config()


def hamming_shading(n: int) -> np.ndarray:
    return 0.54 - 0.46 * np.cos(2.0 * np.pi * np.arange(n) / (n - 1))


def hann_window(n: int) -> np.ndarray:
    """Periodic Hann window (sums to a constant under 50 % overlap)."""
    return 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n) / n)
