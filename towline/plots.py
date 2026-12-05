"""Bearing-time record, true-bearing and plan-view figures."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from .config import DEFAULT, Config  # noqa: E402
from .pipeline import Result  # noqa: E402
from .simulate import Recording  # noqa: E402

BG = "#0b1220"
FG = "#d6deeb"
TRUTH = "#ffffff"
TONAL = "#e76624"        # whale (tonal) - validated dark palette slot 2
BROADBAND = "#338ced"    # ship (broadband) - slot 1
GHOST = "#7f8ea3"
VESSEL = "#00a888"       # slot 3


def _style(ax):
    ax.set_facecolor(BG)
    for s in ax.spines.values():
        s.set_color("#33415c")
    ax.tick_params(colors=FG)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)


def summary_figure(rec: Recording, res: Result, path: str | Path, cfg: Config = DEFAULT,
                   title: str | None = None) -> Path:
    tr = rec.truth
    n = len(res.detections)
    t = tr["t_s"][:n]
    names = rec.source_names
    excess = res.beams_db - res.floor_db[:, None]

    fig, axes = plt.subplots(1, 3, figsize=(16, 7.5), gridspec_kw={"width_ratios": [1.15, 1.3, 1.0]})
    fig.patch.set_facecolor(BG)
    for ax in axes:
        _style(ax)

    # (a) Bearing-time record in cone angle.
    ax = axes[0]
    ax.imshow(np.clip(excess, 0, 12), aspect="auto", cmap="magma", origin="lower",
              extent=[-1, 181, t[0], t[-1]], vmin=0, vmax=12)
    for name in names:
        ax.plot(tr[f"{name}_cone_deg"][:n], t, ls=":", lw=0.8, color=TRUTH, alpha=0.6)
    for ts_f, f in zip(res.tracks, range(n)):
        for trk in ts_f:
            if trk["status"] == 1 and trk["updated"]:
                ax.plot(trk["theta_deg"], t[f], ".", ms=1.6, color=TONAL if trk["tonal"] else BROADBAND)
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([], [], ls="", marker="o", color=TONAL, label="track, tonal (whale)"),
                       Line2D([], [], ls="", marker="o", color=BROADBAND, label="track, broadband (ship)"),
                       Line2D([], [], ls=":", color=TRUTH, label="truth")],
              loc="lower right", facecolor=BG, labelcolor=FG, fontsize=8, edgecolor="#33415c")
    ax.set_xlim(0, 180)
    ax.set_xlabel("cone angle (deg)  0 = forward")
    ax.set_ylabel("time (s)")
    ax.set_title("Bearing-time record (dB above floor)")

    # (b) True bearing: resolved tracks solid, unresolved both candidates grey.
    ax = axes[1]
    for name in names:
        ax.plot(tr[f"{name}_bearing_deg"][:n], t, ls=":", lw=1.0, color=TRUTH, alpha=0.7)
    ax.plot(tr["heading_deg"][:n], t, lw=1.0, color=VESSEL, label="vessel heading")
    for f, ss in enumerate(res.sides):
        for s in ss:
            col = TONAL if s["tonal"] else BROADBAND
            if s["side"] == 0:
                ax.plot([s["bearing_stbd_deg"], s["bearing_port_deg"]], [t[f], t[f]], ".", ms=1.0, color=GHOST)
            else:
                b = s["bearing_stbd_deg"] if s["side"] == 1 else s["bearing_port_deg"]
                ax.plot(b, t[f], ".", ms=1.6, color=col)
    ax.set_xlim(0, 360)
    ax.set_xticks(range(0, 361, 45))
    ax.set_xlabel("true bearing (deg)")
    ax.set_title("True bearing: grey = both candidates, colour = side resolved")
    ax.legend(handles=[Line2D([], [], color=VESSEL, label="vessel heading"),
                       Line2D([], [], ls="", marker="o", color=TONAL, label="resolved, tonal"),
                       Line2D([], [], ls="", marker="o", color=BROADBAND, label="resolved, broadband"),
                       Line2D([], [], ls="", marker="o", color=GHOST, label="unresolved: both candidates"),
                       Line2D([], [], ls=":", color=TRUTH, label="truth")],
              loc="lower center", facecolor=BG, labelcolor=FG, fontsize=8, edgecolor="#33415c")

    # (c) Plan view.
    ax = axes[2]
    ax.plot(tr["x_m"][:n], tr["y_m"][:n], color=VESSEL, lw=2, label="vessel")
    from .geometry import MovingSource
    for spec in rec.meta["scenario"]["sources"]:
        src = MovingSource.from_polar(spec["bearing_deg"], spec["range_m"], spec["course_deg"], spec["speed_mps"])
        p = src.position(t)
        ax.plot(p[:, 0], p[:, 1], lw=2, color=TONAL if spec["kind"] == "humpback" else BROADBAND, label=spec["name"])
        ax.plot(p[-1, 0], p[-1, 1], "o", color=TONAL if spec["kind"] == "humpback" else BROADBAND)
    ax.set_aspect("equal")
    ax.set_xlabel("east (m)")
    ax.set_ylabel("north (m)")
    ax.set_title("Plan view")
    ax.legend(loc="best", facecolor=BG, labelcolor=FG, fontsize=8)

    fig.suptitle(title or f"{rec.meta['scenario']['name']}  seed {rec.meta['seed']}  (simulated)", color=FG)
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)
    return path


def snr_figure(summary: dict, path: str | Path) -> Path:
    """Detection and bearing accuracy against per-hydrophone SNR (held-out seeds, simulated)."""
    runs = [r for r in summary["runs"] if r["tag"].startswith("snr")]
    snrs = sorted({float(r["tag"][3:]) for r in runs})

    def per(key):
        pts = {s: [r["metrics"]["sources"]["whale"][key] for r in runs if float(r["tag"][3:]) == s] for s in snrs}
        return pts

    pd, cov = per("detection_probability"), per("track_coverage")
    e50, e95 = per("bearing_err_median_deg"), per("bearing_err_p95_deg")
    n_seeds = len(summary["seeds"])

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6))
    fig.patch.set_facecolor(BG)
    for ax in axes:
        _style(ax)
        ax.grid(color="#1c2840", lw=0.8)
        ax.set_axisbelow(True)

    ax = axes[0]
    for data, col, label in ((pd, TONAL, "detected in frame"), (cov, BROADBAND, "covered by confirmed track")):
        mean = [np.mean(data[s]) for s in snrs]
        for s in snrs:
            ax.plot([s] * len(data[s]), data[s], "o", ms=3, color=col, alpha=0.35)
        ax.plot(snrs, mean, "-o", lw=2, ms=8, color=col, label=label)
        ax.annotate(label, (snrs[-1], mean[-1]), xytext=(6, 0), textcoords="offset points",
                    color=FG, fontsize=8, va="center")
    ax.set_ylim(0, 1.02)
    ax.set_xlim(snrs[0] - 1, snrs[-1] + 6)
    ax.set_xlabel("whale SNR per hydrophone, 300-1500 Hz (dB)")
    ax.set_ylabel("fraction of calling frames")
    ax.set_title("Whale detection vs SNR")
    ax.legend(loc="lower right", facecolor=BG, labelcolor=FG, fontsize=8, edgecolor="#33415c")

    ax = axes[1]
    for data, col, label in ((e50, TONAL, "median |error|"), (e95, BROADBAND, "95th percentile |error|")):
        med = [np.nanmedian(data[s]) for s in snrs]
        for s in snrs:
            ax.plot([s] * len(data[s]), data[s], "o", ms=3, color=col, alpha=0.35)
        ax.plot(snrs, med, "-o", lw=2, ms=8, color=col, label=label)
    ax.set_xlim(snrs[0] - 1, snrs[-1] + 1)
    ax.set_ylim(bottom=0)
    ax.set_xlabel("whale SNR per hydrophone, 300-1500 Hz (dB)")
    ax.set_ylabel("track bearing error (deg)")
    ax.set_title("Track bearing accuracy vs SNR")
    ax.legend(loc="upper right", facecolor=BG, labelcolor=FG, fontsize=8, edgecolor="#33415c")

    fig.suptitle(f"Simulated, held-out seeds {summary['seeds'][0]}-{summary['seeds'][-1]} "
                 f"({n_seeds} runs x 60 s per point; dots = individual runs, line = mean/median)",
                 color=FG, fontsize=10)
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=BG)
    plt.close(fig)
    return path
