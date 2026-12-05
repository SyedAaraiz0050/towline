"""Narrated explainer video: animated scenes rendered from the project's own data.

    python -m towline.explainer prepare     cache data for the scenes (firmware telemetry, C/Python beams, spectra)
    python -m towline.explainer render      render every scene in parallel and join them (silent, 1920x1080)

Scene timing comes from video/schedule.json, built from the narration clip lengths. The narration
itself is laid in and captioned in DaVinci Resolve (see video/README.md).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import imageio_ffmpeg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VID = ROOT / "video"
CACHE = VID / "cache"
SCENES = VID / "scenes"
REC = ROOT / "results" / "demo_turn_s200"
FPS = 25
W, H = 19.2, 10.8

BG = "#0b1220"
PANEL = "#111a2e"
EDGE = "#33415c"
FG = "#d6deeb"
MUTED = "#8a96ad"
WHALE = "#e76624"
SHIP = "#338ced"
VESSEL = "#00a888"
GHOST = "#7f8ea3"
OK = "#0aac23"

TITLES = {
    "title": ("", ""), "problem": ("1", "Where is the whale?"), "array": ("2", "Direction from time delays"),
    "beam": ("3", "Steering 91 beams"), "btr": ("4", "Bearing over time, and tracking"),
    "mirror": ("5", "Port or starboard?"), "turn": ("5", "Resolving the side with a turn"),
    "firmware": ("6", "The firmware"), "verify": ("7", "How it is verified"), "results": ("8", "Results"),
    "close": ("", ""),
}


# ---------------------------------------------------------------- data
def prepare() -> None:
    from . import recording
    from .beamform import Beamformer
    from .detect import flatness
    from .qemu import HOST_EXE
    from .topside import result_from_telemetry

    CACHE.mkdir(parents=True, exist_ok=True)
    rec = recording.load(REC)
    tr = rec.truth
    res, _, status = result_from_telemetry((REC / "firmware" / "telemetry.bin").read_bytes(),
                                           tr["heading_unwrapped_deg"])
    n = len(res.tracks)
    excess = np.clip(res.beams_db - res.floor_db[:, None], 0, 12).astype(np.float32)

    trk = np.array([(f, k["theta_deg"], k["tonal"]) for f, ks in enumerate(res.tracks) for k in ks
                    if k["status"] == 1 and k["updated"]], dtype=float).reshape(-1, 3)
    sides = []
    for f, ss in enumerate(res.sides):
        for s in ss:
            sides.append((f, s["id"], s["side"], s["bearing_stbd_deg"], s["bearing_port_deg"], s["tonal"]))
    sides = np.array(sides, dtype=float).reshape(-1, 6)

    # A frame with the whale calling, for the beam sweep and the spectra.
    act = np.where((tr["whale_active"][:n] == 1) & (tr["t_s"][:n] < 55))[0]
    py_beams = np.load(REC / "ref" / "beams.npy")
    best = act[np.argmax([py_beams[f, int(round(tr["whale_cone_deg"][f] / 2))] -
                          np.median(py_beams[f]) for f in act])]
    bf = Beamformer()
    bins = bf.beam_bins(bf.spectra(rec.samples, np.array([best])))[0]
    wb, sb = int(round(tr["whale_cone_deg"][best] / 2)), int(round(tr["ship_cone_deg"][best] / 2))

    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(HOST_EXE), str(REC / "array.wav"), tmp], check=True, capture_output=True)
        c_beams = np.fromfile(Path(tmp) / "beams.f32", dtype="<f4").reshape(-1, 91)

    t0 = int(tr["t_s"][best] * rec.fs)
    np.savez_compressed(
        CACHE / "data.npz", excess=excess, trk=trk, sides=sides, t=tr["t_s"][:n],
        heading=tr["heading_deg"][:n], heading_u=tr["heading_unwrapped_deg"][:n],
        x=tr["x_m"][:n], y=tr["y_m"][:n],
        whale_cone=tr["whale_cone_deg"][:n], ship_cone=tr["ship_cone_deg"][:n],
        whale_brg=tr["whale_bearing_deg"][:n], ship_brg=tr["ship_bearing_deg"][:n],
        whale_active=tr["whale_active"][:n],
        sweep_frame=best, sweep_py=py_beams[best], sweep_c=c_beams[best],
        beam_diff_max=float(np.max(np.abs(c_beams - py_beams))),
        spec_whale=bins[wb], spec_ship=bins[sb], flat_whale=flatness(bins[wb]), flat_ship=flatness(bins[sb]),
        freqs=bf.freqs, hydro=rec.samples[t0 - 2 * rec.fs: t0 + 2 * rec.fs, 0].astype(np.float32) / 32768.0,
        insn_max=max(s["insn_max"] for s in status),
        insn_typ=float(np.median([s["insn_last"] for s in status])))
    print(f"cache -> {CACHE / 'data.npz'} (sweep frame {best}, C-Python max diff "
          f"{float(np.max(np.abs(c_beams - py_beams))):.5f} dB)")


# ---------------------------------------------------------------- helpers
def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def ramp(t: float, start: float, dur: float = 0.6) -> float:
    return ease((t - start) / dur)


def frame_base(fig, scene: str, t_global: float, total: float):
    fig.clf()
    fig.patch.set_facecolor(BG)
    num, title = TITLES[scene]
    if title:
        fig.text(0.04, 0.945, f"{num}", color=VESSEL, fontsize=26, weight="bold", va="center")
        fig.text(0.065, 0.945, title, color=FG, fontsize=26, va="center")
    fig.text(0.96, 0.945, "Towline", color=MUTED, fontsize=16, ha="right", va="center")
    fig.text(0.04, 0.025, "All data simulated", color=MUTED, fontsize=12, va="center")
    bar = fig.add_axes([0.0, 0.0, 1.0, 0.006])
    bar.set_axis_off()
    bar.add_patch(Rectangle((0, 0), t_global / total, 1, color=VESSEL))
    bar.set_xlim(0, 1)
    bar.set_ylim(0, 1)


def fade(fig, t: float, dur: float):
    a = max(1 - t / 0.45, (t - (dur - 0.35)) / 0.35, 0.0)
    if a > 0:
        ov = fig.add_axes([0, 0, 1, 1])
        ov.set_axis_off()
        ov.add_patch(Rectangle((0, 0), 1, 1, color=BG, alpha=min(a, 1.0)))


def style(ax, grid=False):
    ax.set_facecolor(PANEL)
    for s in ax.spines.values():
        s.set_color(EDGE)
    ax.tick_params(colors=FG, labelsize=13)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.xaxis.label.set_fontsize(15)
    ax.yaxis.label.set_fontsize(15)
    ax.title.set_color(FG)
    if grid:
        ax.grid(color="#1c2840", lw=0.8)
        ax.set_axisbelow(True)


def text(fig, x, y, s, size=20, color=FG, alpha=1.0, **kw):
    if alpha > 0:
        fig.text(x, y, s, color=color, fontsize=size, alpha=min(alpha, 1.0), **kw)


def fwd(b):
    r = np.radians(b)
    return np.array([np.sin(r), np.cos(r)])


# ---------------------------------------------------------------- scenes
def scene_title(fig, t, d, D, sch):
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    ex = D["excess"]
    k = int(t * 12) % (len(ex) - 400)
    ax.imshow(ex[k:k + 400], aspect="auto", cmap="magma", origin="lower", vmin=0, vmax=12, alpha=0.28)
    text(fig, 0.5, 0.60, "Towline", 80, alpha=ramp(t, 0.3), ha="center", weight="bold")
    text(fig, 0.5, 0.50, "Finding a calling whale with a towed line of hydrophones", 30, alpha=ramp(t, 1.3), ha="center")
    text(fig, 0.5, 0.43, "Embedded C firmware for an Arm Cortex-M4F, verified in an emulator", 22, MUTED,
         alpha=ramp(t, 2.3), ha="center")
    text(fig, 0.5, 0.12, "All data in this video is simulated", 16, MUTED, alpha=ramp(t, 3.3), ha="center")


def scene_problem(fig, t, d, D, sch):
    l3 = sch["L03"]
    ax = fig.add_axes([0.04, 0.08, 0.92 if t < l3 else 0.52, 0.80])
    ax.set_axis_off()
    ax.set_xlim(-12, 8)
    ax.set_ylim(-6.5, 6.5)
    ax.set_aspect("equal")
    vy = -2.5 + 0.06 * t
    ax.add_patch(Polygon([[4.6, vy + 0.9], [4.1, vy - 0.5], [5.1, vy - 0.5]], color=VESSEL))
    ax.plot([4.6, 4.6], [vy - 0.5, vy - 3.4], color=VESSEL, lw=1.2, alpha=0.6)
    ys = np.linspace(vy - 3.4, vy - 5.6, 16)
    ax.plot(np.full(16, 4.6), ys, "o", ms=6, color=FG)
    if t >= l3:
        ax.add_patch(Circle((4.6, ys[0]), 0.45, fill=False, ec=WHALE, lw=2.5))
    ax.text(3.8, vy, "survey vessel, 3 m/s", color=FG, fontsize=16, va="center", ha="right")
    ax.text(3.8, vy - 4.5, "16 hydrophones\n(drawn larger than scale)", color=FG, fontsize=14, va="center", ha="right")
    wx, wy = -8.0, 4.0
    ax.plot(wx, wy, "o", ms=20, color=WHALE)
    ax.text(wx, wy + 1.0, "humpback whale, singing", color=FG, fontsize=16, ha="center")
    for k in range(4):
        r = ((t * 1.6 + k * 2.5) % 10)
        calling = (t % 7) < 4.5
        if calling:
            ax.add_patch(Circle((wx, wy), r, fill=False, ec=WHALE, lw=2, alpha=max(0, 0.6 - r / 16)))
    sx, sy = -9.0, -3.5 + 0.08 * t
    ax.add_patch(Rectangle((sx - 0.7, sy - 0.3), 1.4, 0.6, color=SHIP))
    ax.text(sx, sy - 1.2, "louder ship", color=FG, fontsize=16, ha="center")
    for k in range(5):
        r = ((t * 1.6 + k * 2.0) % 10)
        ax.add_patch(Circle((sx, sy), r, fill=False, ec=SHIP, lw=1.5, alpha=max(0, 0.45 - r / 20)))
    if t >= l3:
        a = ramp(t, l3)
        ax2 = fig.add_axes([0.60, 0.40, 0.36, 0.38])
        style(ax2)
        h = D["hydro"]
        n = min(len(h), int(len(h) * min(1.0, (t - l3) / 5.0)) + 2)
        ax2.plot(np.arange(n) / 8000.0, h[:n], color=FG, lw=0.6, alpha=a)
        ax2.set_xlim(0, len(h) / 8000.0)
        lim = np.max(np.abs(h)) * 1.1
        ax2.set_ylim(-lim, lim)
        ax2.set_xlabel("time (s)")
        ax2.set_yticks([])
        ax2.set_title("What one hydrophone records", fontsize=18, color=FG)
        text(fig, 0.60, 0.29, "It hears the whale...", 22, alpha=ramp(t, l3 + 2))
        text(fig, 0.60, 0.23, "...but not which direction it came from.", 22, WHALE, alpha=ramp(t, l3 + 4))


def scene_array(fig, t, d, D, sch):
    ax = fig.add_axes([0.03, 0.10, 0.60, 0.78])
    ax.set_axis_off()
    ax.set_xlim(-11, 11)
    ax.set_ylim(-5, 9)
    ax.set_aspect("equal")
    theta = 40.0
    u = np.array([np.cos(np.radians(theta)), np.sin(np.radians(theta))])   # +x = towards the bow
    xs = (7.5 - np.arange(16)) * 1.0       # element 0 is forward-most (right)
    ax.annotate("", xy=(10.5, -1.6), xytext=(6.5, -1.6),
                arrowprops=dict(arrowstyle="->", color=VESSEL, lw=2))
    ax.text(8.5, -2.4, "towards the bow", color=VESSEL, fontsize=14, ha="center")
    speed = 2.2
    proj = xs * u[0]
    lam = 6.0
    front0 = 14.0 - speed * max(t - 0.8, 0)
    hit_time = (14.0 - proj) / speed + 0.8
    for k in range(4):
        s = front0 + k * lam
        if -12 < s < 16:
            p = s * u
            v = np.array([-u[1], u[0]])
            a, b = p - 14 * v, p + 14 * v
            ax.plot([a[0], b[0]], [a[1], b[1]], color=WHALE, lw=2.5, alpha=0.75)
    ax.annotate("", xy=(3.5 * u[0], 3.5 * u[1]), xytext=(7.5 * u[0], 7.5 * u[1]),
                arrowprops=dict(arrowstyle="->", color=WHALE, lw=2.5))
    ax.text(7.8 * u[0], 7.8 * u[1] + 0.3, "sound from the whale", color=WHALE, fontsize=15)
    for n, x in enumerate(xs):
        lit = 0.0 <= t - hit_time[n] < 0.5
        ax.plot(x, 0, "o", ms=16 if lit else 11, color=WHALE if lit else FG,
                mec="white" if lit else FG)
    ax.plot([xs[-1], xs[0]], [0, 0], color=FG, lw=1, alpha=0.4, zorder=0)
    ax.text(0, -1.0, "16 hydrophones, 0.5 m apart", color=FG, fontsize=15, ha="center")
    ang = np.linspace(0, np.radians(theta), 30)
    ax.plot(3 * np.cos(ang) + xs[0], 3 * np.sin(ang), color=MUTED, lw=1.5)
    ax.text(xs[0] + 3.3, 1.0, "θ = 40°", color=FG, fontsize=15)

    ax2 = fig.add_axes([0.68, 0.30, 0.28, 0.50])
    style(ax2, grid=True)
    dt_ms = np.arange(16) * 0.5 * np.cos(np.radians(theta)) / 1500.0 * 1000
    shown = np.where(t >= hit_time, dt_ms, np.nan)
    ax2.barh(np.arange(16), np.nan_to_num(shown), color=WHALE, height=0.6)
    ax2.set_xlim(0, 4.2)
    ax2.set_ylim(15.6, -0.6)
    ax2.set_xlabel("arrival time after hydrophone 0 (ms)")
    ax2.set_ylabel("hydrophone")
    ax2.set_title("Arrival times", fontsize=18, color=FG)
    text(fig, 0.66, 0.20, "Delay between neighbours:", 18, alpha=ramp(t, 6))
    text(fig, 0.66, 0.16, "d·cos θ / c = 0.5 × cos 40° / 1500 = 0.26 ms", 18, alpha=ramp(t, 6))
    text(fig, 0.66, 0.10, "The pattern of delays encodes the direction.", 18, WHALE, alpha=ramp(t, 8))
    text(fig, 0.03, 0.08, "Animation slowed about 10,000 times", 13, MUTED)


def scene_beam(fig, t, d, D, sch):
    steps = ["16 channels\n× 1024 samples", "Hann window\n+ FFT", "154 bins\n300–1500 Hz", "steer 91 beams\n0° to 180°",
             "sum power\nper beam"]
    for i, s in enumerate(steps):
        a = ramp(t, 0.8 + i * 1.6)
        x = 0.05 + i * 0.185
        if a > 0:
            box = FancyBboxPatch((x, 0.74), 0.15, 0.10, boxstyle="round,pad=0.008", transform=fig.transFigure,
                                 fc=PANEL, ec=VESSEL if i >= 3 else EDGE, lw=2, alpha=a)
            fig.patches.append(box)
            fig.text(x + 0.075, 0.79, s, color=FG, fontsize=16, ha="center", va="center", alpha=a)
            if i:
                fig.patches.append(FancyArrowPatch((x - 0.033, 0.79), (x - 0.003, 0.79), transform=fig.transFigure,
                                                   arrowstyle="->", mutation_scale=18, color=MUTED, alpha=a))
    text(fig, 0.05, 0.68, "every 64 ms", 16, MUTED, alpha=ramp(t, 1))

    sweep0, sweep_dur = sch["L06"] - 3.0, 7.0
    phi = 180 * ease((t - sweep0) / sweep_dur)
    ax = fig.add_axes([0.05, 0.10, 0.32, 0.50])
    ax.set_axis_off()
    ax.set_xlim(-1.2, 1.2)
    ax.set_ylim(-0.3, 1.2)
    ax.set_aspect("equal")
    ax.plot(np.linspace(-0.75, 0.75, 16), np.zeros(16), "o", color=FG, ms=7)
    ang = np.radians(phi)
    ax.annotate("", xy=(np.cos(ang), np.sin(ang)), xytext=(0, 0),
                arrowprops=dict(arrowstyle="->", color=VESSEL, lw=3))
    arc = np.linspace(0, np.pi, 100)
    ax.plot(np.cos(arc), np.sin(arc), color=EDGE, lw=1)
    ax.text(1.05, -0.12, "0° bow", color=MUTED, fontsize=14, ha="center")
    ax.text(-1.05, -0.12, "180° stern", color=MUTED, fontsize=14, ha="center")
    ax.text(0, 1.1, f"steering to {phi:5.1f}°", color=VESSEL, fontsize=18, ha="center")

    ax2 = fig.add_axes([0.45, 0.12, 0.50, 0.48])
    style(ax2, grid=True)
    th = np.arange(91) * 2.0
    p = D["sweep_py"] - np.sort(D["sweep_py"])[22]
    m = th <= phi
    ax2.fill_between(th[m], 0, p[m], color=VESSEL, alpha=0.25)
    ax2.plot(th[m], p[m], color=VESSEL, lw=2.5)
    ax2.axvline(phi, color=VESSEL, lw=1, alpha=0.5)
    ax2.set_xlim(0, 180)
    ax2.set_ylim(-1, max(p) + 2.5)
    ax2.set_xlabel("steering angle from the bow (deg)")
    ax2.set_ylabel("beam power above noise (dB)")
    ax2.set_title("One real frame from the simulation", fontsize=17, color=FG)
    if phi >= 179:
        f = int(D["sweep_frame"])
        for cone, col, lab in ((D["whale_cone"][f], WHALE, "whale"), (D["ship_cone"][f], SHIP, "ship")):
            i = int(round(cone / 2))
            k = max(range(max(i - 3, 0), min(i + 4, 91)), key=lambda j: p[j])
            ax2.annotate(f"{lab} {th[k]:.0f}°", (th[k], p[k]), xytext=(th[k] + 6, p[k] + 1.2), color=FG,
                         fontsize=17, arrowprops=dict(arrowstyle="-", color=col, lw=2))
            ax2.plot(th[k], p[k], "o", ms=12, color=col)


def scene_btr(fig, t, d, D, sch):
    ex, tt, trk = D["excess"], D["t"], D["trk"]
    tau = min(58.0, 2.6 * t + 0.5)
    f = int(np.searchsorted(tt, tau))
    ax = fig.add_axes([0.06, 0.09, 0.46, 0.79])
    style(ax)
    ax.imshow(ex[:max(f, 2)], aspect="auto", cmap="magma", origin="lower", vmin=0, vmax=12,
              extent=[-1, 181, tt[0], tt[max(f, 2) - 1]], interpolation="nearest")
    ax.set_xlim(0, 180)
    ax.set_ylim(0, 60)
    ax.set_xlabel("cone angle from the bow (deg)")
    ax.set_ylabel("time (s)")
    l8 = sch["L08"]
    if t >= l8 - 0.5:
        sel = trk[:, 0] <= f
        a = ramp(t, l8 - 0.5)
        ax.scatter(trk[sel, 1], tt[trk[sel, 0].astype(int)], s=9, c=[WHALE if v else SHIP for v in trk[sel, 2]],
                   linewidths=0, alpha=a)
        ax.legend(handles=[plt.Line2D([], [], ls="", marker="o", color=WHALE, label="whale track"),
                           plt.Line2D([], [], ls="", marker="o", color=SHIP, label="ship track")],
                  loc="upper right", facecolor=PANEL, labelcolor=FG, fontsize=14, edgecolor=EDGE)
    text(fig, 0.56, 0.80, "Each row = one 64 ms frame of 91 beams", 19)
    text(fig, 0.56, 0.75, "Ship: a steady trace near 96°", 19, SHIP, alpha=ramp(t, 3.5))
    text(fig, 0.56, 0.70, "Whale: short bursts near 42°, only while calling", 19, WHALE, alpha=ramp(t, 5.5))
    if t >= l8 + 5.5:
        a = ramp(t, l8 + 5.5)
        fr = D["freqs"]
        for j, (spec, col, lab, fl) in enumerate(((D["spec_whale"], WHALE, "whale beam: tonal", D["flat_whale"]),
                                                  (D["spec_ship"], SHIP, "ship beam: broadband", D["flat_ship"]))):
            ax2 = fig.add_axes([0.57 + j * 0.205, 0.17, 0.18, 0.36])
            style(ax2)
            ax2.plot(fr, 10 * np.log10(spec / spec.max() + 1e-12), color=col, lw=1.5, alpha=a)
            ax2.set_ylim(-40, 3)
            ax2.set_xlabel("Hz", fontsize=12)
            ax2.set_title(f"{lab}\nflatness {fl:.2f}", fontsize=15, color=FG)
            ax2.tick_params(labelsize=10)
        text(fig, 0.56, 0.60, "Kalman tracker coasts through silences", 19, alpha=ramp(t, l8 + 0.5))
        text(fig, 0.56, 0.08, "Spectral flatness separates tonal song from broadband noise", 16, MUTED, alpha=a)
    elif t >= l8:
        text(fig, 0.56, 0.60, "Kalman tracker coasts through silences", 19, alpha=ramp(t, l8 + 0.5))


def scene_mirror(fig, t, d, D, sch):
    ax = fig.add_axes([0.03, 0.07, 0.56, 0.83])
    ax.set_axis_off()
    ax.set_xlim(-11, 11)
    ax.set_ylim(-10, 10)
    ax.set_aspect("equal")
    l10 = sch["L10"]
    turn0 = l10 + 3.5
    psi = 45.0 * ease((t - turn0) / 4.0)
    real_b = 320.0
    rel = (real_b - psi + 180) % 360 - 180
    cone = abs(rel)
    ghost_b = (psi + cone) % 360
    R = 8.0
    ax.add_patch(Circle((0, 0), R, fill=False, ec=EDGE, lw=1, ls=":"))
    for b, lab in ((0, "N"), (90, "E"), (180, "S"), (270, "W")):
        p = (R + 0.8) * fwd(b)
        ax.text(p[0], p[1], lab, color=MUTED, fontsize=14, ha="center", va="center")
    u = fwd(psi)
    a0, a1 = -1.0 * u, -4.0 * u
    ax.add_patch(Polygon([1.2 * u, 0.5 * fwd(psi + 140), 0.5 * fwd(psi - 140)], color=VESSEL))
    ax.plot([a0[0], a1[0]], [a0[1], a1[1]], color=FG, lw=4)
    ax.text(*(1.6 * u + np.array([0.3, 0])), f"heading {psi:03.0f}°", color=VESSEL, fontsize=16)
    pr, pg = R * fwd(real_b), R * fwd(ghost_b)
    ax.plot([0, pr[0]], [0, pr[1]], color=WHALE, lw=2.5)
    ax.plot([0, pg[0]], [0, pg[1]], color=GHOST, lw=2.5, ls="--")
    ax.plot(*pr, "o", ms=22, color=WHALE)
    ax.plot(*pg, "o", ms=22, mfc="none", mec=GHOST, mew=2.5)
    ax.text(pr[0] - 0.6, pr[1] + 0.9, "real whale", color=WHALE, fontsize=17, ha="right")
    ax.text(pg[0] + 0.6, pg[1] + 0.9, "mirror image", color=GHOST, fontsize=17)
    if t >= turn0:
        trail = np.linspace(40, ghost_b if ghost_b > 40 else 40, 40)
        ax.plot(*np.array([R * 0.92 * fwd(b) for b in trail]).T, color=GHOST, lw=3, alpha=0.6)
    text(fig, 0.62, 0.80, "A line array only measures the angle", 21)
    text(fig, 0.62, 0.75, "from its own axis (the cone angle).", 21)
    text(fig, 0.62, 0.66, f"Cone angle now: {cone:4.1f}°", 21, VESSEL, alpha=ramp(t, 2))
    text(fig, 0.62, 0.61, "Port and starboard give identical delays.", 21, alpha=ramp(t, 4))
    if t >= l10:
        text(fig, 0.62, 0.48, f"Real bearing:    {real_b:05.1f}°", 22, WHALE, alpha=ramp(t, l10 + 0.5), family="monospace")
        text(fig, 0.62, 0.43, f"Mirror bearing:  {ghost_b:05.1f}°", 22, GHOST, alpha=ramp(t, l10 + 0.5), family="monospace")
    if t >= turn0 + 4.2:
        text(fig, 0.62, 0.33, "45° turn: the mirror moved 90°,", 21, alpha=ramp(t, turn0 + 4.2))
        text(fig, 0.62, 0.28, "the real bearing did not move.", 21, WHALE, alpha=ramp(t, turn0 + 4.2))


def scene_turn(fig, t, d, D, sch):
    tt, ex = D["t"], D["excess"]
    tau = 54.0 + 2.0 * t
    f = int(min(np.searchsorted(tt, tau), len(tt) - 1))
    lo = max(0.0, tau - 30.0)
    f0 = int(np.searchsorted(tt, lo))
    sides = D["sides"]
    cur = sides[sides[:, 0] == f]
    header = f"t = {tt[f]:5.1f} s    heading {D['heading'][f]:05.1f}°"
    if 60.0 <= tt[f] <= 75.0:
        header += "    TURNING"
    text(fig, 0.04, 0.875, header, 20)
    rows = []
    for s in cur:
        kind = "whale (tonal)    " if s[5] else "ship (broadband) "
        if s[2] == 0:
            rows.append((f"{kind} side ?     candidates {s[3]:05.1f}° / {s[4]:05.1f}°", GHOST))
        else:
            b = s[3] if s[2] == 1 else s[4]
            rows.append((f"{kind} {'PORT     ' if s[2] == -1 else 'STARBOARD'} true bearing {b:05.1f}°",
                         WHALE if s[5] else SHIP))
    for i, (r, c) in enumerate(rows[:3]):
        text(fig, 0.42, 0.875 - i * 0.035, r, 17, c, family="monospace")

    ax = fig.add_axes([0.05, 0.09, 0.40, 0.68])
    style(ax)
    ax.imshow(ex[f0:f + 1], aspect="auto", cmap="magma", origin="lower", vmin=0, vmax=12,
              extent=[-1, 181, tt[f0], tt[f]], interpolation="nearest")
    trk = D["trk"]
    sel = (trk[:, 0] >= f0) & (trk[:, 0] <= f)
    ax.scatter(trk[sel, 1], tt[trk[sel, 0].astype(int)], s=8, c=[WHALE if v else SHIP for v in trk[sel, 2]], linewidths=0)
    ax.set_xlim(0, 180)
    ax.set_ylim(lo, max(tau, lo + 30))
    ax.set_xlabel("cone angle (deg)")
    ax.set_ylabel("time (s)")
    ax.set_title("Beams and tracks (cone angle)", fontsize=17, color=FG)

    ax2 = fig.add_axes([0.52, 0.09, 0.44, 0.68])
    style(ax2)
    sel = (sides[:, 0] >= f0) & (sides[:, 0] <= f)
    s = sides[sel]
    un = s[s[:, 2] == 0]
    ax2.scatter(np.r_[un[:, 3], un[:, 4]], np.r_[tt[un[:, 0].astype(int)], tt[un[:, 0].astype(int)]],
                s=5, color=GHOST, linewidths=0)
    rs = s[s[:, 2] != 0]
    b = np.where(rs[:, 2] == 1, rs[:, 3], rs[:, 4])
    ax2.scatter(b, tt[rs[:, 0].astype(int)], s=9, c=[WHALE if v else SHIP for v in rs[:, 5]], linewidths=0)
    seg = slice(f0, f + 1)
    ax2.plot(D["whale_brg"][seg], tt[seg], ":", color="white", lw=1.2, alpha=0.7)
    ax2.plot(D["ship_brg"][seg], tt[seg], ":", color="white", lw=1.2, alpha=0.7)
    ax2.plot(D["heading"][seg], tt[seg], color=VESSEL, lw=2)
    ax2.set_xlim(0, 360)
    ax2.set_xticks(range(0, 361, 45))
    ax2.set_ylim(lo, max(tau, lo + 30))
    ax2.set_xlabel("true bearing (deg)")
    ax2.set_title("True bearing (grey = both candidates)", fontsize=17, color=FG)
    ax2.legend(handles=[plt.Line2D([], [], color=VESSEL, label="vessel heading"),
                        plt.Line2D([], [], ls="", marker="o", color=GHOST, label="unresolved candidates"),
                        plt.Line2D([], [], ls=":", color="white", label="truth")],
               loc="lower left", facecolor=PANEL, labelcolor=FG, fontsize=13, edgecolor=EDGE)


def scene_firmware(fig, t, d, D, sch):
    boxes = [("16 hydrophones\n8 kHz, 16-bit", 0.03, PANEL),
             ("Cortex-M4F firmware\n\nwindow + FFT\n91-beam delay-and-sum\ndetector\nKalman tracker\ntelemetry encoder", 0.24, PANEL),
             ("serial link\nRS-485, 115 200 baud\nCOBS framing + CRC-16", 0.50, PANEL),
             ("topside computer\n\ndecoder\nleft/right resolver\ndisplay", 0.74, PANEL)]
    for i, (s, x, c) in enumerate(boxes):
        a = ramp(t, 0.8 + i * 2.2)
        if a <= 0:
            continue
        w = 0.22 if i in (1, 3) else 0.18
        fig.patches.append(FancyBboxPatch((x, 0.52), w, 0.30, boxstyle="round,pad=0.01", transform=fig.transFigure,
                                          fc=c, ec=VESSEL if i == 1 else EDGE, lw=2.5 if i == 1 else 1.5, alpha=a))
        fig.text(x + w / 2, 0.67, s, color=FG, fontsize=17, ha="center", va="center", alpha=a, linespacing=1.4)
        if i:
            px = boxes[i - 1][1] + (0.22 if i - 1 in (1, 3) else 0.18)
            fig.patches.append(FancyArrowPatch((px + 0.005, 0.67), (x - 0.008, 0.67), transform=fig.transFigure,
                                               arrowstyle="->", mutation_scale=22, color=MUTED, lw=2, alpha=a))
    text(fig, 0.24, 0.47, "Portable C99 · no heap · no recursion · -Werror", 16, VESSEL, alpha=ramp(t, 3.5))
    text(fig, 0.24, 0.435, "runs on an emulated Cortex-M4F (QEMU)", 16, MUTED, alpha=ramp(t, 4.5))
    l14 = sch["L14"]
    tiles = [("code", 13.1, 1024, "KB"), ("RAM", 95.1, 256, "KB"),
             ("instructions / 64 ms frame", D["insn_typ"] / 1e6, 7.68, "M"), ("telemetry", 2.55, 11.5, "kB/s")]
    notes = ["of 1 MB flash", "of 256 KB SRAM", f"peak {D['insn_max'] / 1e6:.2f} M ≈ 61 % of 120 MHz", "of the 11.5 kB/s link"]
    for i, ((lab, v, cap, unit), note) in enumerate(zip(tiles, notes)):
        a = ramp(t, l14 - 0.5 + i * 1.6)
        if a <= 0:
            continue
        x = 0.03 + i * 0.24
        fig.patches.append(FancyBboxPatch((x, 0.10), 0.21, 0.24, boxstyle="round,pad=0.01", transform=fig.transFigure,
                                          fc=PANEL, ec=EDGE, lw=1.5, alpha=a))
        fig.text(x + 0.015, 0.30, lab, color=MUTED, fontsize=15, alpha=a)
        fig.text(x + 0.015, 0.215, f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}", color=FG, fontsize=34,
                 weight="bold", alpha=a)
        frac = min(v / cap, 1.0) * ease((t - (l14 - 0.5 + i * 1.6)) / 1.2)
        fig.patches.append(Rectangle((x + 0.015, 0.165), 0.18, 0.014, transform=fig.transFigure, color=EDGE, alpha=a))
        fig.patches.append(Rectangle((x + 0.015, 0.165), 0.18 * frac, 0.014, transform=fig.transFigure, color=VESSEL,
                                     alpha=a))
        fig.text(x + 0.015, 0.125, note, color=MUTED, fontsize=13, alpha=a)


def scene_verify(fig, t, d, D, sch):
    th = np.arange(91) * 2.0
    ax = fig.add_axes([0.06, 0.45, 0.42, 0.38])
    style(ax, grid=True)
    ax.plot(th, D["sweep_py"], color=VESSEL, lw=5, alpha=0.6, label="Python reference (float64)")
    ax.plot(th, D["sweep_c"], color=WHALE, lw=1.6, ls="--", label="C firmware core (float32)", alpha=ramp(t, 1.5))
    ax.set_xlim(0, 180)
    ax.set_ylabel("beam power (dB)")
    ax.set_xticklabels([])
    ax.legend(loc="upper right", facecolor=PANEL, labelcolor=FG, fontsize=13, edgecolor=EDGE)
    ax2 = fig.add_axes([0.06, 0.12, 0.42, 0.28])
    style(ax2, grid=True)
    diff = (D["sweep_c"] - D["sweep_py"]) * 1000
    ax2.plot(th, diff * ramp(t, 3), color=FG, lw=1.5)
    ax2.set_ylim(-0.5, 0.5)
    ax2.set_xlim(0, 180)
    ax2.set_xlabel("steering angle (deg)")
    ax2.set_ylabel("C − Python\n(thousandths of a dB)")
    checks = ["Beam power within 0.0002 dB on every frame",
              "Detection bearings within 0.011°",
              "Track IDs and decisions identical, every frame",
              "Emulated Cortex-M4F = PC build (to 1 LSB)",
              "28 Python tests, C unit tests, CI on every push"]
    for i, c in enumerate(checks):
        a = ramp(t, 1.0 + i * 1.5)
        text(fig, 0.54, 0.76 - i * 0.09, "✓", 26, OK, alpha=a, weight="bold")
        text(fig, 0.575, 0.763 - i * 0.09, c, 20, alpha=a)


def scene_results(fig, t, d, D, sch, summary):
    ag = summary["aggregate"]
    dm, sc, no = ag["demo_turn"], ag["straight_course"], ag["noise_only"]
    side_ok = dm["whale"]["side"]["correct"] + dm["ship"]["side"]["correct"]
    tiles = [("side resolved correctly", f"{side_ok} / {2 * dm['runs']}", "whale and ship, 10 unseen seeds"),
             ("whale bearing error", f"{dm['whale']['bearing_err_median_deg_median']:.2f}°", "median (95th pct "
              f"{dm['whale']['bearing_err_p95_deg_median']:.1f}°)"),
             ("false tracks in noise", f"{no['false_tracks_total']}", f"{no['runs']} × 120 s of noise only"),
             ("straight course", f"{sc['whale']['side']['unresolved']} / {sc['runs']}", "correctly left unresolved")]
    for i, (lab, val, note) in enumerate(tiles):
        a = ramp(t, 0.8 + i * 1.8)
        if a <= 0:
            continue
        x = 0.04 + i * 0.235
        fig.patches.append(FancyBboxPatch((x, 0.62), 0.21, 0.22, boxstyle="round,pad=0.01", transform=fig.transFigure,
                                          fc=PANEL, ec=EDGE, lw=1.5, alpha=a))
        fig.text(x + 0.015, 0.80, lab, color=MUTED, fontsize=15, alpha=a)
        fig.text(x + 0.015, 0.70, val, color=FG, fontsize=40, weight="bold", alpha=a)
        fig.text(x + 0.015, 0.645, note, color=MUTED, fontsize=13, alpha=a)
    runs = [r for r in summary["runs"] if r["tag"].startswith("snr")]
    snrs = sorted({float(r["tag"][3:]) for r in runs})
    ax = fig.add_axes([0.06, 0.10, 0.40, 0.42])
    style(ax, grid=True)
    k = ease((t - 2.0) / 5.0) * (len(snrs) - 1)
    for key, col, lab in (("detection_probability", WHALE, "detected in frame"),
                          ("track_coverage", SHIP, "covered by a track")):
        m = [np.mean([r["metrics"]["sources"]["whale"][key] for r in runs if float(r["tag"][3:]) == s]) for s in snrs]
        n = int(np.floor(k)) + 1
        ax.plot(snrs[:n], m[:n], "-o", color=col, lw=2.5, ms=9, label=lab)
    ax.set_xlim(snrs[0] - 1, snrs[-1] + 1)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("whale SNR per hydrophone (dB)")
    ax.set_ylabel("fraction of calling frames")
    ax.set_title("Whale detection vs signal-to-noise ratio", fontsize=17, color=FG)
    ax.legend(loc="lower right", facecolor=PANEL, labelcolor=FG, fontsize=13, edgecolor=EDGE)
    l17 = sch["L17"]
    lims = ["Whale fades out below about −12 dB per hydrophone",
            "A louder ship passing within ~30° masks the whale",
            "QEMU counts instructions, not cycles: no silicon timing claim",
            "Straight array, simple propagation, simulated ocean"]
    if t >= l17 - 0.3:
        text(fig, 0.52, 0.47, "Limits", 24, alpha=ramp(t, l17 - 0.3), weight="bold")
        for i, s in enumerate(lims):
            text(fig, 0.52, 0.40 - i * 0.07, "•  " + s, 18, alpha=ramp(t, l17 + 0.6 + i * 1.6))


def scene_close(fig, t, d, D, sch):
    text(fig, 0.5, 0.62, "Towline", 64, alpha=ramp(t, 0.2), ha="center", weight="bold")
    text(fig, 0.5, 0.52, "github.com/SyedAaraiz0050/towline", 30, VESSEL, alpha=ramp(t, 0.8), ha="center")
    text(fig, 0.5, 0.43, "Syed Aaraiz Ur Rehman", 24, alpha=ramp(t, 1.4), ha="center")
    text(fig, 0.5, 0.18, "Python · C99 · Arm GNU Toolchain · QEMU · narration: DaVinci Resolve AI voice", 16, MUTED,
         alpha=ramp(t, 2.0), ha="center")


SCENE_FUNCS = {"title": scene_title, "problem": scene_problem, "array": scene_array, "beam": scene_beam,
               "btr": scene_btr, "mirror": scene_mirror, "turn": scene_turn, "firmware": scene_firmware,
               "verify": scene_verify, "results": scene_results, "close": scene_close}


def render_scene(args) -> str:
    name, start, dur, total, line_offsets = args
    from matplotlib.animation import FFMpegWriter
    plt.rcParams["animation.ffmpeg_path"] = imageio_ffmpeg.get_ffmpeg_exe()
    plt.rcParams["font.family"] = "DejaVu Sans"
    D = dict(np.load(CACHE / "data.npz"))
    summary = json.loads((ROOT / "results" / "eval" / "summary.json").read_text(encoding="utf-8"))
    fig = plt.figure(figsize=(W, H), dpi=100)
    out = SCENES / f"{name}.mp4"
    writer = FFMpegWriter(fps=FPS, codec="libx264",
                          extra_args=["-pix_fmt", "yuv420p", "-crf", "17", "-preset", "slow"])
    fn = SCENE_FUNCS[name]
    with writer.saving(fig, str(out), dpi=100):
        for i in range(int(round(dur * FPS))):
            t = i / FPS
            frame_base(fig, name, start + t, total)
            if name == "results":
                fn(fig, t, dur, D, line_offsets, summary)
            else:
                fn(fig, t, dur, D, line_offsets)
            fade(fig, t, dur)
            writer.grab_frame(facecolor=BG)
    plt.close(fig)
    return str(out)


def render(only: list[str] | None = None, workers: int = 6) -> Path:
    sch = json.loads((VID / "schedule.json").read_text(encoding="utf-8"))
    SCENES.mkdir(parents=True, exist_ok=True)
    jobs = []
    for s in sch["scenes"]:
        offs = {l["id"]: l["scene_offset_s"] for l in sch["lines"] if l["scene"] == s["scene"]}
        if not only or s["scene"] in only:
            jobs.append((s["scene"], s["start_s"], s["duration_s"], sch["total_s"], offs))
    with ProcessPoolExecutor(workers) as ex:
        for out in ex.map(render_scene, jobs):
            print("rendered", out, flush=True)
    return join(sch)


def join(sch: dict) -> Path:
    """Concatenate the scene clips. Names are relative to the list file, so paths containing quotes are safe."""
    (SCENES / "concat.txt").write_text("".join(f"file '{s['scene']}.mp4'\n" for s in sch["scenes"]), encoding="utf-8")
    final = VID / "towline_explainer_silent.mp4"
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", "concat.txt", "-c", "copy", str(final)], check=True, cwd=SCENES)
    print("joined ->", final)
    return final


CAPTION_STYLE = ("FontName=DejaVu Sans,FontSize=10.5,PrimaryColour=&H00EBDED6,BorderStyle=1,Outline=0,Shadow=0,"
                 "Alignment=2,MarginV=8")


def mux(voice_render: Path) -> list[Path]:
    """Final assembly: animation scaled to 88 % above a caption band, captions from towline_explainer.srt
    (timed by Resolve's transcription, text corrected against the script), narration audio taken from the
    Resolve render and normalised to -16 LUFS. Writes a 1080p master and a smaller copy for email."""
    import matplotlib as mpl
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    master, email = VID / "towline_explainer_1080p.mp4", VID / "towline_explainer_email.mp4"
    with tempfile.TemporaryDirectory() as tmp:          # libass filter paths cannot contain quotes
        tmp = Path(tmp)
        (tmp / "fonts").mkdir()
        (tmp / "subs.srt").write_bytes((VID / "towline_explainer.srt").read_bytes())
        font = Path(mpl.get_data_path()) / "fonts" / "ttf" / "DejaVuSans.ttf"
        (tmp / "fonts" / font.name).write_bytes(font.read_bytes())
        graph = (f"[0:v]scale=1690:950:flags=lanczos,pad=1920:1080:115:0:color=0x0b1220,"
                 f"subtitles=subs.srt:fontsdir=fonts:force_style='{CAPTION_STYLE}'[v];"
                 f"[1:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
        subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(VID / "towline_explainer_silent.mp4"),
                        "-i", str(voice_render), "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
                        "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(master)], check=True, cwd=tmp)
    subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-y", "-i", str(master), "-c:v", "libx264", "-crf", "21",
                    "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
                    str(email)], check=True)
    return [master, email]


def main(argv: list[str]) -> int:
    if argv and argv[0] == "prepare":
        prepare()
    elif argv and argv[0] == "mux":
        print(mux(Path(argv[1])))
    elif argv and argv[0] == "join":
        join(json.loads((VID / "schedule.json").read_text(encoding="utf-8")))
    elif argv and argv[0] == "render":
        render(argv[1:] or None)
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
