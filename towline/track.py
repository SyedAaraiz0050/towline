"""Constant-velocity Kalman tracker in cone angle, with M-of-N track management.

The order of operations is part of the specification (``docs/design/05-tracking-and-ambiguity.md``
section 1) because the C core must make identical decisions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import TrackerConfig
from .detect import Detection

TENTATIVE, CONFIRMED = 0, 1


@dataclass
class Track:
    id: int
    status: int
    x: np.ndarray            # [theta_deg, rate_dps]
    P: np.ndarray            # 2x2
    hits: int = 1
    misses: int = 0
    age: int = 0
    last_update: int = 0
    flatness: float = 0.5
    updated: bool = True


class Tracker:
    def __init__(self, cfg: TrackerConfig, dt: float):
        self.cfg = cfg
        self.dt = dt
        self.F = np.array([[1.0, dt], [0.0, 1.0]])
        q = cfg.q_deg2_per_s3
        self.Q = q * np.array([[dt ** 3 / 3.0, dt ** 2 / 2.0], [dt ** 2 / 2.0, dt]])
        self.R = cfg.sigma_meas_deg ** 2
        self.coast_frames = int(round(cfg.confirmed_coast_s / dt))
        self.hit_mask = (1 << cfg.confirm_window) - 1
        self.tracks: list[Track] = []
        self.next_id = 1

    def is_tonal(self, t: Track) -> bool:
        return t.flatness < self.cfg.tonal_threshold

    def _class_ok(self, t: Track, d: Detection) -> bool:
        """A confirmed tonal track rejects clearly broadband detections and vice versa."""
        c = self.cfg
        if not c.class_gate or t.status != CONFIRMED:
            return True
        if t.flatness < c.tonal_threshold and d.flatness > c.det_broadband_min:
            return False
        if t.flatness > c.broadband_track_min and d.flatness < c.det_tonal_max:
            return False
        return True

    def step(self, frame: int, dets: list[Detection]) -> list[Track]:
        c = self.cfg
        # 1. Predict.
        for t in self.tracks:
            t.x = self.F @ t.x
            t.P = self.F @ t.P @ self.F.T + self.Q
            t.age += 1
            t.updated = False

        # 2. Gate and associate: sort by (d2, track id, detection index), assign greedily.
        pairs = []
        for t in self.tracks:
            s = t.P[0, 0] + self.R
            for j, d in enumerate(dets):
                nu = d.theta_deg - t.x[0]
                d2 = nu * nu / s
                if d2 <= c.gate_d2 and abs(nu) <= c.gate_abs_deg and self._class_ok(t, d):
                    pairs.append((d2, t.id, j))
        pairs.sort()
        assigned_track: dict[int, int] = {}
        used_det: set[int] = set()
        for _, tid, j in pairs:
            if tid in assigned_track or j in used_det:
                continue
            assigned_track[tid] = j
            used_det.add(j)

        # 3. Update.
        for t in self.tracks:
            if t.id in assigned_track:
                d = dets[assigned_track[t.id]]
                s = t.P[0, 0] + self.R
                k = t.P[:, 0] / s
                nu = d.theta_deg - t.x[0]
                t.x = t.x + k * nu
                t.P = t.P - np.outer(k, k) * s
                t.hits = ((t.hits << 1) | 1) & self.hit_mask
                t.misses = 0
                t.last_update = frame
                t.flatness += c.flatness_alpha * (d.flatness - t.flatness)
                t.updated = True
            else:
                t.hits = (t.hits << 1) & self.hit_mask
                t.misses += 1
            t.x[0] = min(max(t.x[0], 0.0), 180.0)

        # 4. Confirm and delete, preserving order.
        keep = []
        for t in self.tracks:
            if t.status == TENTATIVE:
                if bin(t.hits).count("1") >= c.confirm_hits:
                    t.status = CONFIRMED
                elif t.age >= c.confirm_window or t.misses >= c.tentative_max_misses:
                    continue
            if t.status == CONFIRMED and frame - t.last_update > self.coast_frames:
                continue
            keep.append(t)
        self.tracks = keep

        # 5. Spawn tentative tracks from unused detections, strongest first.
        for j, d in enumerate(dets):
            if j in used_det or len(self.tracks) >= c.max_tracks:
                continue
            if any(abs(d.theta_deg - t.x[0]) <= c.spawn_exclusion_deg for t in self.tracks):
                continue
            self.tracks.append(Track(
                id=self.next_id, status=TENTATIVE,
                x=np.array([d.theta_deg, 0.0]),
                P=np.diag([self.R, c.init_rate_sigma_dps ** 2]),
                last_update=frame, flatness=d.flatness))
            self.next_id += 1
        return self.tracks

    def snapshot(self) -> list[dict]:
        return [{
            "id": t.id, "status": t.status, "theta_deg": float(t.x[0]), "rate_dps": float(t.x[1]),
            "sigma_deg": float(np.sqrt(t.P[0, 0])), "flatness": float(t.flatness),
            "tonal": int(self.is_tonal(t)), "age": t.age, "hits": t.hits, "updated": int(t.updated),
        } for t in self.tracks]
