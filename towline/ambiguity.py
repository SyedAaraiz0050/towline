"""Left/right (port/starboard) resolution for line-array tracks, using the vessel's turns.

A track's two candidate true bearings are psi + theta (starboard) and psi - theta (port).
During a turn the real one stays nearly constant and the mirror swings by about twice the
heading change. Rule and thresholds: ``docs/design/05-tracking-and-ambiguity.md`` section 2.
Processing is causal: the decision at frame f uses only frames <= f.

Track stitching: a wet-end track often breaks during a turn, because the source's cone
angle moves at the turn rate while the source is silent. When a track ends, its history
is kept for ``handover_s``. A new confirmed track whose candidate true bearing matches the
old one's on the same side takes over that history (and its side, if already resolved).
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .config import ResolverConfig
from .track import CONFIRMED

STARBOARD, PORT, UNRESOLVED = 1, -1, 0


def wrap180(a):
    return (np.asarray(a) + 180.0) % 360.0 - 180.0


@dataclass
class SideState:
    side: int = UNRESOLVED
    resolved_frame: int = -1
    inherited: bool = False
    flips: int = 0
    parent: int = 0
    hist: deque = field(default_factory=deque)   # (frame, theta, heading) of updated frames


@dataclass
class Retired:
    track_id: int
    frame: int
    state: SideState


class Resolver:
    def __init__(self, cfg: ResolverConfig, dt: float):
        self.cfg = cfg
        self.window = int(round(cfg.window_s / dt))
        self.handover_frames = int(round(cfg.handover_s / dt))
        self.headings: deque[tuple[int, float]] = deque()
        self.state: dict[int, SideState] = {}
        self.retired: list[Retired] = []

    def step(self, frame: int, heading_u: float, tracks: list[dict]) -> list[dict]:
        self.headings.append((frame, heading_u))
        while self.headings[0][0] <= frame - self.window:
            self.headings.popleft()

        live = {t["id"] for t in tracks if t["status"] == CONFIRMED}
        for tid in [i for i in self.state if i not in live]:
            st = self.state.pop(tid)
            if st.hist:
                self.retired.append(Retired(tid, frame, st))
        self.retired = [r for r in self.retired if frame - r.frame <= self.handover_frames]

        out = []
        for t in tracks:
            if t["status"] != CONFIRMED:
                continue
            tid, theta = t["id"], t["theta_deg"]
            st = self.state.setdefault(tid, SideState())
            if t["updated"]:
                st.hist.append((frame, theta, heading_u))
                if st.parent == 0:
                    self._try_stitch(tid, st, frame, theta, heading_u)
            while st.hist and st.hist[0][0] <= frame - self.window:
                st.hist.popleft()
            self._evaluate(st, frame)

            b_stbd = float(np.mod(heading_u + theta, 360.0))
            b_port = float(np.mod(heading_u - theta, 360.0))
            out.append({"id": tid, "theta_deg": theta, "side": st.side,
                        "bearing_deg": {STARBOARD: b_stbd, PORT: b_port}.get(st.side),
                        "bearing_stbd_deg": b_stbd, "bearing_port_deg": b_port,
                        "resolved_frame": st.resolved_frame, "inherited": int(st.inherited),
                        "flips": st.flips, "parent": st.parent, "tonal": t.get("tonal", 0)})
        return out

    def _try_stitch(self, tid: int, st: SideState, frame: int, theta: float, heading_u: float) -> None:
        for r in reversed(self.retired):
            _, r_theta, r_heading = r.state.hist[-1]
            sides = [s for s in (STARBOARD, PORT)
                     if abs(wrap180(heading_u + s * theta - (r_heading + s * r_theta))) <= self.cfg.handover_deg]
            if not sides or (r.state.side != UNRESOLVED and r.state.side not in sides):
                continue
            st.parent = r.track_id
            st.hist = deque(sorted(list(r.state.hist) + list(st.hist)))
            if r.state.side != UNRESOLVED and st.side == UNRESOLVED:
                st.side, st.resolved_frame, st.inherited = r.state.side, frame, True
            self.retired.remove(r)
            return

    def _evaluate(self, st: SideState, frame: int) -> None:
        c = self.cfg
        hd = np.array([v for _, v in self.headings])
        if hd.max() - hd.min() < c.min_heading_span_deg:
            return
        if len(st.hist) < c.min_update_fraction * self.window:
            return
        arr = np.array(st.hist)
        frames, theta, heading = arr[:, 0], arr[:, 1], arr[:, 2]
        rms = {}
        for s in (STARBOARD, PORT):
            beta = heading + s * theta
            coef = np.polyfit(frames, beta, 1)
            rms[s] = float(np.sqrt(np.mean((beta - np.polyval(coef, frames)) ** 2)))
        best = min(rms, key=rms.get)
        worst = -best
        if rms[best] <= c.max_rms_deg and rms[worst] >= c.min_rms_ratio * max(rms[best], 1e-6):
            if st.side == UNRESOLVED:
                st.side, st.resolved_frame = best, frame
            elif st.side != best:
                st.side, st.resolved_frame, st.inherited = best, frame, False
                st.flips += 1
