"""Per-frame peak detection: median floor, local maxima, parabolic refinement, spectral flatness."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import ProcessingConfig

FLAT_EPS = 1e-30


@dataclass(frozen=True)
class Detection:
    theta_deg: float
    excess_db: float
    flatness: float
    beam: int


def noise_floor_db(power_db: np.ndarray, rank: int) -> float:
    """Lower-quartile beam power (``rank``-th smallest).

    Low-frequency beams are tens of degrees wide, so two sources can lift more than half
    of the beams; the median then sits above the true noise level and hides the weaker one.
    """
    return float(np.sort(power_db)[rank])


def flatness(beam_spectrum: np.ndarray) -> float:
    s = np.asarray(beam_spectrum, dtype=float) + FLAT_EPS
    return float(np.exp(np.mean(np.log(s))) / np.mean(s))


def detect_frame(power_db: np.ndarray, beam_bins: np.ndarray, proc: ProcessingConfig) -> tuple[float, list[Detection]]:
    """Return the noise floor and up to ``max_detections`` detections, strongest first."""
    floor = noise_floor_db(power_db, proc.floor_rank)
    n = len(power_db)
    cands = []
    for i in range(n):
        left = power_db[i - 1] if i > 0 else -np.inf
        right = power_db[i + 1] if i < n - 1 else -np.inf
        excess = power_db[i] - floor
        if power_db[i] > left and power_db[i] > right and excess >= proc.detect_threshold_db:
            cands.append((-excess, i))
    cands.sort()
    dets = []
    for neg_excess, i in cands[: proc.max_detections]:
        theta = i * proc.theta_step_deg
        if 0 < i < n - 1:
            ym, y0, yp = power_db[i - 1], power_db[i], power_db[i + 1]
            denom = ym - 2.0 * y0 + yp
            if denom < 0.0:
                delta = float(np.clip(0.5 * (ym - yp) / denom, -0.5, 0.5))
                theta += delta * proc.theta_step_deg
        dets.append(Detection(theta_deg=float(theta), excess_db=float(-neg_excess),
                              flatness=flatness(beam_bins[i]), beam=i))
    return floor, dets
