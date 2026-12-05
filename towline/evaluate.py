"""Metrics against ground truth (definitions: ``docs/design/08-verification-and-evaluation.md`` section 3)."""
from __future__ import annotations

import numpy as np

from .config import DEFAULT, Config
from .pipeline import Result
from .simulate import Recording

DET_TOL_DEG = 5.0
TRACK_TOL_DEG = 5.0
FALSE_TOL_DEG = 10.0
CONE_MIN, CONE_MAX = 20.0, 160.0


def turn_end_s(scenario: dict) -> float | None:
    turns = scenario.get("vessel", {}).get("turns", [])
    if not turns:
        return None
    return max(t["start_s"] + abs(t["delta_deg"]) / t["rate_dps"] for t in turns)


def evaluate_run(rec: Recording, res: Result, cfg: Config = DEFAULT) -> dict:
    tr = rec.truth
    names = rec.source_names
    n_frames = len(res.detections)
    t_s = tr["t_s"][:n_frames]

    out: dict = {"frames": n_frames, "sources": {}}
    false_dets = 0
    for f, dets in enumerate(res.detections):
        cones = [tr[f"{n}_cone_deg"][f] for n in names if tr[f"{n}_active"][f]]
        false_dets += sum(all(abs(d.theta_deg - c) > FALSE_TOL_DEG for c in cones) for d in dets)
    out["false_detections_per_frame"] = false_dets / max(n_frames, 1)

    confirmed = {}
    for f, ts in enumerate(res.tracks):
        for t in ts:
            if t["status"] == 1:
                confirmed.setdefault(t["id"], []).append((f, t["theta_deg"]))
    near_any = {tid: any(any(abs(th - tr[f"{n}_cone_deg"][f]) <= FALSE_TOL_DEG for n in names) for f, th in v)
                for tid, v in confirmed.items()}
    out["confirmed_tracks"] = len(confirmed)
    out["false_tracks"] = int(sum(not ok for ok in near_any.values()))

    side_by_frame = [{s["id"]: s for s in ss} for ss in res.sides]
    t_turn_end = turn_end_s(rec.meta.get("scenario", {}))
    for name in names:
        cone = tr[f"{name}_cone_deg"][:n_frames]
        active = tr[f"{name}_active"][:n_frames].astype(bool)
        valid = active & (cone >= CONE_MIN) & (cone <= CONE_MAX)
        hits = [any(abs(d.theta_deg - cone[f]) <= DET_TOL_DEG for d in res.detections[f]) for f in np.where(valid)[0]]

        errors, covered, ids = [], 0, []
        for f in np.where(valid)[0]:
            cands = [(abs(t["theta_deg"] - cone[f]), t) for t in res.tracks[f] if t["status"] == 1]
            cands = [c for c in cands if c[0] <= TRACK_TOL_DEG]
            if cands:
                _, t = min(cands, key=lambda c: c[0])
                errors.append(t["theta_deg"] - cone[f])
                covered += 1
                ids.append(t["id"])
        err = np.abs(errors) if errors else np.array([np.nan])

        # Side: the last confirmed track assigned to this source, at the last frame it existed.
        side_result, decision_s = "no track", None
        assigned = [tid for tid, v in confirmed.items()
                    if np.median([abs(th - tr[f"{name}_cone_deg"][f]) for f, th in v]) <= TRACK_TOL_DEG]
        if assigned:
            tid = max(assigned, key=lambda i: confirmed[i][-1][0])
            f_last = confirmed[tid][-1][0]
            s = side_by_frame[f_last].get(tid)
            if s is None or s["side"] == 0:
                side_result = "unresolved"
            else:
                side_result = "correct" if s["side"] == tr[f"{name}_side"][f_last] else "wrong"
                decision_s = float(t_s[s["resolved_frame"]])
        out["sources"][name] = {
            "valid_frames": int(valid.sum()),
            "detection_probability": float(np.mean(hits)) if hits else None,
            "track_coverage": covered / max(int(valid.sum()), 1),
            "bearing_err_median_deg": float(np.median(err)),
            "bearing_err_p95_deg": float(np.percentile(err, 95)),
            "bearing_bias_deg": float(np.mean(errors)) if errors else None,
            "track_ids": sorted(set(ids)),
            "side": side_result,
            "side_decision_s": decision_s,
            "side_delay_after_turn_s": (decision_s - t_turn_end) if (decision_s is not None and t_turn_end) else None,
        }
    return out
