"""Held-out evaluation (docs/design/08 sections 2-4): scenario suite and SNR sweep on seeds 100-109.

    python -m towline.experiments [--seeds 100-109] [--workers 6] [--out results/eval]

Writes summary.json (per-run metrics and aggregates) and figures. Parameters were tuned on
seeds 0-4 only; nothing here feeds back into the configuration.
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import __version__
from .evaluate import evaluate_run
from .pipeline import run
from .simulate import load_scenario, simulate

ROOT = Path(__file__).resolve().parent.parent
SNR_POINTS = [-18.0, -15.0, -12.0, -9.0, -6.0, -3.0]


def _sweep_scenario(snr_db: float) -> dict:
    sc = load_scenario(ROOT / "scenarios" / "demo_turn.json")
    sc["name"] = f"snr_sweep_{snr_db:+.0f}dB"
    sc["duration_s"] = 60
    sc["vessel"]["turns"] = []
    sc["sources"] = [dict(s, snr_db=snr_db) for s in sc["sources"] if s["name"] == "whale"]
    return sc


def jobs(seeds: list[int]) -> list[tuple[str, dict, int]]:
    out = []
    for name in ("demo_turn", "straight_course", "noise_only", "crossing"):
        sc = load_scenario(ROOT / "scenarios" / f"{name}.json")
        out += [(name, sc, s) for s in seeds]
    for snr in SNR_POINTS:
        out += [(f"snr{snr:+.0f}", _sweep_scenario(snr), s) for s in seeds]
    return out


def _one(job: tuple[str, dict, int]) -> dict:
    tag, sc, seed = job
    rec = simulate(copy.deepcopy(sc), seed)
    res = run(rec)
    m = evaluate_run(rec, res)
    tonal = {}
    for name in rec.source_names:
        ids = set(m["sources"][name]["track_ids"])
        flags = [t["tonal"] for ts in res.tracks for t in ts if t["id"] in ids and t["status"] == 1]
        tonal[name] = float(np.mean(flags)) if flags else None
    return {"tag": tag, "seed": seed, "metrics": m, "tonal_fraction": tonal,
            "clipped": rec.meta["clipped_samples"]}


def _vals(runs, src, key):
    return [r["metrics"]["sources"][src][key] for r in runs
            if src in r["metrics"]["sources"] and r["metrics"]["sources"][src][key] is not None]


def aggregate(results: list[dict]) -> dict:
    by = {}
    for r in results:
        by.setdefault(r["tag"], []).append(r)
    agg = {}
    for tag, runs in by.items():
        a = {"runs": len(runs), "false_tracks_total": int(sum(r["metrics"]["false_tracks"] for r in runs)),
             "false_detections_per_frame_mean": float(np.mean([r["metrics"]["false_detections_per_frame"] for r in runs])),
             "frames_total": int(sum(r["metrics"]["frames"] for r in runs))}
        for src in ("whale", "ship"):
            if not any(src in r["metrics"]["sources"] for r in runs):
                continue
            sides = _vals(runs, src, "side")
            delays = _vals(runs, src, "side_delay_after_turn_s")
            a[src] = {
                "valid_frames_total": int(sum(_vals(runs, src, "valid_frames"))),
                "detection_probability_mean": float(np.mean(_vals(runs, src, "detection_probability"))),
                "detection_probability_min": float(np.min(_vals(runs, src, "detection_probability"))),
                "track_coverage_mean": float(np.mean(_vals(runs, src, "track_coverage"))),
                "bearing_err_median_deg_median": float(np.nanmedian(_vals(runs, src, "bearing_err_median_deg"))),
                "bearing_err_p95_deg_median": float(np.nanmedian(_vals(runs, src, "bearing_err_p95_deg"))),
                "bearing_err_p95_deg_max": float(np.nanmax(_vals(runs, src, "bearing_err_p95_deg"))),
                "track_ids_per_run_mean": float(np.mean([len(r["metrics"]["sources"][src]["track_ids"]) for r in runs])),
                "side": {k: sides.count(k) for k in ("correct", "wrong", "unresolved", "no track")},
                "side_delay_after_turn_s": {"median": float(np.median(delays)), "max": float(np.max(delays))} if delays else None,
                "tonal_fraction_mean": float(np.mean([r["tonal_fraction"][src] for r in runs if r["tonal_fraction"].get(src) is not None]))
                if any(r["tonal_fraction"].get(src) is not None for r in runs) else None,
            }
        agg[tag] = a
    return agg


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="towline.experiments")
    p.add_argument("--seeds", default="100-109")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--out", type=Path, default=ROOT / "results" / "eval")
    a = p.parse_args(argv)
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    all_jobs = jobs(seeds)
    t0 = time.time()
    results = []
    with ProcessPoolExecutor(a.workers) as ex:
        for i, r in enumerate(ex.map(_one, all_jobs), 1):
            results.append(r)
            print(f"[{i}/{len(all_jobs)}] {r['tag']} seed {r['seed']} ({time.time() - t0:.0f} s)", flush=True)
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    summary = {"towline_version": __version__, "commit": commit or None, "seeds": seeds, "simulated": True,
               "aggregate": aggregate(results), "runs": results}
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary["aggregate"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
