"""Dry end: rebuild beams, detections and tracks from the firmware's telemetry, then resolve sides.

This is the path a real topside computer would take: it never sees the raw samples, only the
quantised messages from the wet end (docs/design/03).
"""
from __future__ import annotations

import numpy as np

from .ambiguity import Resolver
from .config import DEFAULT, Config
from .detect import Detection
from .pipeline import Result
from .telemetry import BEAMS, DETECTIONS, STATUS, TRACKS, DecodeStats, by_frame, decode_stream


def result_from_telemetry(data: bytes, heading_unwrapped_deg: np.ndarray, cfg: Config = DEFAULT
                          ) -> tuple[Result, DecodeStats, list[dict]]:
    msgs, stats = decode_stream(data)
    frames = by_frame(msgs)
    n = max(frames) + 1 if frames else 0
    proc = cfg.proc
    beams = np.full((n, proc.n_beams), np.nan, dtype=np.float32)
    floors = np.full(n, np.nan)
    res = Result(beams_db=beams, floor_db=floors)
    resolver = Resolver(cfg.resolver, proc.dt_s)
    status = [m.body | {"frame": m.frame} for m in msgs if m.type == STATUS]
    for f in range(n):
        fm = frames.get(f, {})
        if BEAMS in fm:
            b = fm[BEAMS].body
            floors[f] = b["floor_db"]
            beams[f] = b["floor_db"] + np.asarray(b["excess_db"], dtype=np.float32)
        dets = [Detection(theta_deg=d["theta_deg"], excess_db=d["excess_db"], flatness=d["flatness"],
                          beam=int(round(d["theta_deg"] / proc.theta_step_deg)))
                for d in fm[DETECTIONS].body["detections"]] if DETECTIONS in fm else []
        tracks = fm[TRACKS].body["tracks"] if TRACKS in fm else []
        res.detections.append(dets)
        res.tracks.append(tracks)
        res.sides.append(resolver.step(f, float(heading_unwrapped_deg[f]), tracks))
    return res, stats, status
