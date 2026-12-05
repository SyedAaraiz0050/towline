"""Recording -> beams, detections, tracks and side decisions (Python reference chain)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .ambiguity import Resolver
from .beamform import Beamformer
from .config import DEFAULT, Config
from .detect import Detection, detect_frame
from .recording import write_columns
from .simulate import Recording
from .track import Tracker


@dataclass
class Result:
    beams_db: np.ndarray                      # (F, n_beams) float32
    floor_db: np.ndarray                      # (F,)
    detections: list[list[Detection]] = field(default_factory=list)
    tracks: list[list[dict]] = field(default_factory=list)
    sides: list[list[dict]] = field(default_factory=list)

    def detection_columns(self) -> dict[str, np.ndarray]:
        rows = [(f, d.theta_deg, d.excess_db, d.flatness, d.beam)
                for f, ds in enumerate(self.detections) for d in ds]
        return _columns(rows, ["frame", "theta_deg", "excess_db", "flatness", "beam"])

    def track_columns(self) -> dict[str, np.ndarray]:
        keys = ["id", "status", "theta_deg", "rate_dps", "sigma_deg", "flatness", "tonal", "age", "hits", "updated"]
        rows = [(f, *(t[k] for k in keys)) for f, ts in enumerate(self.tracks) for t in ts]
        return _columns(rows, ["frame", *keys])

    def side_columns(self) -> dict[str, np.ndarray]:
        keys = ["id", "theta_deg", "side", "bearing_stbd_deg", "bearing_port_deg", "resolved_frame", "inherited", "flips", "parent", "tonal"]
        rows = [(f, *(s[k] for k in keys)) for f, ss in enumerate(self.sides) for s in ss]
        return _columns(rows, ["frame", *keys])

    def save(self, directory: str | Path) -> Path:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        np.save(d / "beams.npy", self.beams_db)
        np.save(d / "floor.npy", self.floor_db)
        write_columns(d / "detections.csv", self.detection_columns())
        write_columns(d / "tracks.csv", self.track_columns())
        write_columns(d / "sides.csv", self.side_columns())
        return d


def _columns(rows, names):
    if not rows:
        return {n: np.array([]) for n in names}
    cols = list(zip(*rows))
    return {n: np.array(c) for n, c in zip(names, cols)}


def run(rec: Recording, cfg: Config = DEFAULT) -> Result:
    proc = cfg.proc
    bf = Beamformer(cfg)
    tracker = Tracker(cfg.tracker, proc.dt_s)
    resolver = Resolver(cfg.resolver, proc.dt_s)
    heading = rec.truth["heading_unwrapped_deg"]

    n_frames = proc.frame_count(len(rec.samples))
    beams = np.zeros((n_frames, proc.n_beams), dtype=np.float32)
    floors = np.zeros(n_frames)
    result = Result(beams_db=beams, floor_db=floors)
    for frames, power_db, beam_bins in bf.process(rec.samples):
        for i, f in enumerate(frames):
            floor, dets = detect_frame(power_db[i], beam_bins[i], proc)
            beams[f] = power_db[i]
            floors[f] = floor
            tracker.step(int(f), dets)
            snap = tracker.snapshot()
            result.detections.append(dets)
            result.tracks.append(snap)
            result.sides.append(resolver.step(int(f), float(heading[f]), snap))
    return result
