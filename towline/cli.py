"""Command line: ``python -m towline <command>``.

  simulate SCENARIO [--seed N] --out DIR     write array.wav, truth.csv, meta.json
  process  DIR                               run the reference chain, write DIR/ref/*
  demo     SCENARIO [--seed N] --out DIR     simulate + process + metrics + figure
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import pipeline, plots, recording
from .evaluate import evaluate_run
from .simulate import load_scenario, simulate


def _simulate(args) -> Path:
    rec = simulate(load_scenario(args.scenario), args.seed)
    out = recording.save(rec, args.out)
    print(f"recording -> {out}  ({len(rec.samples) / rec.fs:.0f} s, clipped {rec.meta['clipped_samples']})")
    return out


def _process(directory: Path) -> None:
    rec = recording.load(directory)
    res = pipeline.run(rec)
    ref = res.save(directory / "ref")
    metrics = evaluate_run(rec, res)
    (ref / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    fig = plots.summary_figure(rec, res, ref / "summary.png")
    print(f"reference outputs -> {ref}\nfigure -> {fig}")
    print(json.dumps(metrics, indent=2))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="towline")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("simulate")
    s.add_argument("scenario")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--out", required=True)
    pr = sub.add_parser("process")
    pr.add_argument("dir")
    d = sub.add_parser("demo")
    d.add_argument("scenario")
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--out", required=True)
    args = p.parse_args(argv)

    if args.cmd == "simulate":
        _simulate(args)
    elif args.cmd == "process":
        _process(Path(args.dir))
    elif args.cmd == "demo":
        _process(_simulate(args))


if __name__ == "__main__":
    main()
