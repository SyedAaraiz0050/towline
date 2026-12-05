"""Golden-vector equivalence between the Python reference and the C core (docs/design/08 section 1).

    python -m towline.golden make                      write firmware/tests/golden/<case>/
    python -m towline.golden check --exe PATH          run the C host runner on each case and compare

Inputs are regenerated deterministically from scenarios and seeds, so they are not committed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .beamform import Beamformer
from .config import DEFAULT
from .detect import detect_frame
from .recording import read_columns, write_columns
from .simulate import load_scenario, simulate
from .track import Tracker

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "firmware" / "tests" / "golden"
TOL_BEAM_DB = 0.05
TOL_THETA_DEG = 0.05


def _cases() -> dict[str, np.ndarray]:
    fs = DEFAULT.proc.fs_hz
    plane = {"name": "plane_wave", "duration_s": 4,
             "vessel": {"speed_mps": 0.0, "heading_deg": 0.0},
             "sources": [{"name": "src", "kind": "ship", "bearing_deg": 60.0, "range_m": 2000.0,
                          "course_deg": 0.0, "speed_mps": 0.0, "snr_db": 10.0}]}
    noise = {"name": "noise_only", "duration_s": 6, "vessel": {"speed_mps": 3.0, "heading_deg": 0.0}, "sources": []}
    demo = simulate(load_scenario(ROOT / "scenarios" / "demo_turn.json"), seed=0).samples
    crossing = simulate(load_scenario(ROOT / "scenarios" / "crossing.json"), seed=0).samples
    return {
        "crossing_full": crossing,    # 120 s: the class gate fires here (prevents an identity swap)
        "plane_wave": simulate(plane, seed=0).samples,
        "demo_turn_excerpt": demo[55 * fs: 67 * fs],
        "noise_only": simulate(noise, seed=0).samples,
    }


def reference(samples: np.ndarray):
    """Beams, floors, detections and tracks from the Python reference, frame by frame."""
    proc = DEFAULT.proc
    bf = Beamformer()
    trk = Tracker(DEFAULT.tracker, proc.dt_s)
    beams, floors, det_rows, trk_rows = [], [], [], []
    for frames, power_db, bins in bf.process(samples):
        for i, f in enumerate(frames):
            floor, dets = detect_frame(power_db[i], bins[i], proc)
            trk.step(int(f), dets)
            beams.append(power_db[i])
            floors.append(floor)
            det_rows += [(int(f), d.theta_deg, d.excess_db, d.flatness, d.beam) for d in dets]
            trk_rows += [(int(f), t["id"], t["status"], t["theta_deg"], t["rate_dps"], t["sigma_deg"],
                          t["flatness"], t["tonal"], t["age"], t["hits"], t["updated"]) for t in trk.snapshot()]
    return np.array(beams), np.array(floors), det_rows, trk_rows


DET_COLS = ["frame", "theta_deg", "excess_db", "flatness", "beam"]
TRK_COLS = ["frame", "id", "status", "theta_deg", "rate_dps", "sigma_deg", "flatness", "tonal", "age", "hits", "updated"]


def make() -> None:
    for name, samples in _cases().items():
        d = GOLDEN / name
        (d / "expected").mkdir(parents=True, exist_ok=True)
        wavfile.write(d / "input.wav", DEFAULT.proc.fs_hz, samples)
        beams, floors, dets, trks = reference(samples)
        np.save(d / "expected" / "beams.npy", beams)
        np.save(d / "expected" / "floor.npy", floors)
        write_columns(d / "expected" / "detections.csv", {c: np.array([r[i] for r in dets]) for i, c in enumerate(DET_COLS)})
        write_columns(d / "expected" / "tracks.csv", {c: np.array([r[i] for r in trks]) for i, c in enumerate(TRK_COLS)})
        print(f"{name}: {len(beams)} frames, {len(dets)} detections, {len(trks)} track rows")


def _by_frame(cols: dict, n_frames: int) -> list[list[dict]]:
    out = [[] for _ in range(n_frames)]
    if len(cols.get("frame", [])) == 0:
        return out
    keys = list(cols)
    for i in range(len(cols["frame"])):
        out[int(cols["frame"][i])].append({k: cols[k][i] for k in keys})
    return out


def compare(case_dir: Path, c_dir: Path) -> dict:
    exp = case_dir / "expected"
    pb = np.load(exp / "beams.npy")
    n = len(pb)
    cb = np.fromfile(c_dir / "beams.f32", dtype="<f4").reshape(-1, pb.shape[1])
    pf, cf = np.load(exp / "floor.npy"), np.fromfile(c_dir / "floor.f32", dtype="<f4")
    rep = {"frames_py": n, "frames_c": len(cb)}
    if len(cb) != n:
        rep["pass"] = False
        return rep
    rep["beam_max_abs_db"] = float(np.max(np.abs(cb - pb)))
    rep["floor_max_abs_db"] = float(np.max(np.abs(cf - pf)))

    pd_, cd_ = _by_frame(read_columns(exp / "detections.csv"), n), _by_frame(read_columns(c_dir / "detections.csv"), n)
    thr = DEFAULT.proc.detect_threshold_db
    count_mismatch, borderline, det_err = 0, 0, 0.0
    for f in range(n):
        if len(pd_[f]) != len(cd_[f]):
            # Borderline: a peak within tolerance of the threshold may legitimately flip.
            near = np.abs((pb[f] - pf[f]) - thr) <= TOL_BEAM_DB
            if near.any():
                borderline += 1
            else:
                count_mismatch += 1
            continue
        for a, b in zip(pd_[f], cd_[f]):
            det_err = max(det_err, abs(float(a["theta_deg"]) - float(b["theta_deg"])))
    rep.update(det_count_mismatch_frames=count_mismatch, det_borderline_frames=borderline, det_theta_max_abs_deg=det_err)

    pt, ct = _by_frame(read_columns(exp / "tracks.csv"), n), _by_frame(read_columns(c_dir / "tracks.csv"), n)
    trk_mismatch, trk_err, first_bad = 0, 0.0, None
    for f in range(n):
        ka = [(int(t["id"]), int(t["status"])) for t in pt[f]]
        kb = [(int(t["id"]), int(t["status"])) for t in ct[f]]
        if ka != kb:
            trk_mismatch += 1
            first_bad = f if first_bad is None else first_bad
            continue
        for a, b in zip(pt[f], ct[f]):
            trk_err = max(trk_err, abs(float(a["theta_deg"]) - float(b["theta_deg"])))
    rep.update(track_id_status_mismatch_frames=trk_mismatch, track_theta_max_abs_deg=trk_err, first_track_mismatch_frame=first_bad)
    rep["pass"] = bool(rep["beam_max_abs_db"] <= TOL_BEAM_DB and count_mismatch == 0 and det_err <= TOL_THETA_DEG
                       and trk_mismatch == 0 and trk_err <= TOL_THETA_DEG)
    return rep


def check(exe: Path) -> int:
    ok = True
    for case in sorted(p for p in GOLDEN.iterdir() if p.is_dir()):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([str(exe), str(case / "input.wav"), tmp], check=True, capture_output=True)
            rep = compare(case, Path(tmp))
        ok &= rep["pass"]
        print(f"{case.name:20s} {'PASS' if rep['pass'] else 'FAIL'}  " +
              "  ".join(f"{k}={v:.4g}" if isinstance(v, float) else f"{k}={v}" for k, v in rep.items() if k != "pass"))
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="towline.golden")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("make")
    c = sub.add_parser("check")
    c.add_argument("--exe", required=True, type=Path)
    a = p.parse_args(argv)
    if a.cmd == "make":
        make()
        return 0
    return check(a.exe)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
