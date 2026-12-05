"""Vessel, towed-array and source kinematics.

Coordinates: x east, y north, metres. Headings and bearings are degrees clockwise
from north. Cone angle 0 deg points forward along the array (towards the vessel).
Side is +1 for starboard, -1 for port.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import ArrayConfig


def forward_unit(heading_deg: np.ndarray | float) -> np.ndarray:
    h = np.radians(heading_deg)
    return np.stack([np.sin(h), np.cos(h)], axis=-1)


def starboard_unit(heading_deg: np.ndarray | float) -> np.ndarray:
    h = np.radians(heading_deg)
    return np.stack([np.cos(h), -np.sin(h)], axis=-1)


def bearing_of(vec: np.ndarray) -> np.ndarray:
    """True bearing (deg, 0..360) of a displacement vector."""
    return np.mod(np.degrees(np.arctan2(vec[..., 0], vec[..., 1])), 360.0)


def cone_side(heading_deg, vec):
    """Cone angle (deg) and side (+1 starboard / -1 port) of ``vec`` seen from an array on ``heading_deg``."""
    vec = np.asarray(vec, dtype=float)
    dist = np.linalg.norm(vec, axis=-1)
    cos_t = np.einsum("...i,...i->...", forward_unit(heading_deg), vec) / dist
    cone = np.degrees(np.arccos(np.clip(cos_t, -1.0, 1.0)))
    side = np.where(np.einsum("...i,...i->...", starboard_unit(heading_deg), vec) >= 0.0, 1, -1)
    return cone, side


@dataclass(frozen=True)
class Turn:
    start_s: float
    delta_deg: float
    rate_dps: float


class VesselTrack:
    """Constant-speed vessel following straight legs and constant-rate turns."""

    def __init__(self, speed_mps: float, heading_deg: float, turns: list[Turn],
                 t_start: float, t_end: float, rate_hz: float = 100.0):
        self.t = np.arange(t_start, t_end + 2.0 / rate_hz, 1.0 / rate_hz)
        heading = np.full_like(self.t, heading_deg)
        for turn in sorted(turns, key=lambda tr: tr.start_s):
            duration = abs(turn.delta_deg) / turn.rate_dps
            progress = np.clip((self.t - turn.start_s) / duration, 0.0, 1.0)
            heading = heading + turn.delta_deg * progress
        self.heading_unwrapped = heading
        vel = speed_mps * forward_unit(heading)
        dt = np.diff(self.t)[:, None]
        steps = 0.5 * (vel[1:] + vel[:-1]) * dt
        pos = np.vstack([np.zeros((1, 2)), np.cumsum(steps, axis=0)])
        # Reference the position so the vessel is at the origin at t = 0.
        pos -= np.array([np.interp(0.0, self.t, pos[:, 0]), np.interp(0.0, self.t, pos[:, 1])])
        self.pos = pos

    def heading(self, t: np.ndarray) -> np.ndarray:
        return np.mod(np.interp(t, self.t, self.heading_unwrapped), 360.0)

    def heading_unwrapped_at(self, t: np.ndarray) -> np.ndarray:
        return np.interp(t, self.t, self.heading_unwrapped)

    def position(self, t: np.ndarray) -> np.ndarray:
        return np.stack([np.interp(t, self.t, self.pos[:, 0]),
                         np.interp(t, self.t, self.pos[:, 1])], axis=-1)

    def point_behind(self, t: np.ndarray, distance_m: float) -> np.ndarray:
        """Position ``distance_m`` astern of the vessel along the current heading (straight-array model)."""
        return self.position(t) - distance_m * forward_unit(self.heading_unwrapped_at(t))

    def element_position(self, t: np.ndarray, n: int, arr: ArrayConfig) -> np.ndarray:
        return self.point_behind(t, arr.tow_length_m + n * arr.spacing_m)


@dataclass(frozen=True)
class MovingSource:
    """Source moving at constant velocity; position at t = 0 is given relative to the vessel's start."""

    x0: float
    y0: float
    vx: float
    vy: float

    @classmethod
    def from_polar(cls, bearing_deg: float, range_m: float, course_deg: float, speed_mps: float):
        p = range_m * forward_unit(bearing_deg)
        v = speed_mps * forward_unit(course_deg)
        return cls(float(p[0]), float(p[1]), float(v[0]), float(v[1]))

    def position(self, t: np.ndarray) -> np.ndarray:
        t = np.asarray(t, dtype=float)
        return np.stack([self.x0 + self.vx * t, self.y0 + self.vy * t], axis=-1)


def emission_delay(src: MovingSource, receiver_xy: np.ndarray, t: np.ndarray, c: float,
                   iterations: int = 3) -> np.ndarray:
    """Propagation delay tau solving tau = |s(t - tau) - r(t)| / c for each reception time t."""
    tau = np.linalg.norm(src.position(t) - receiver_xy, axis=-1) / c
    for _ in range(iterations):
        tau = np.linalg.norm(src.position(t - tau) - receiver_xy, axis=-1) / c
    return tau
