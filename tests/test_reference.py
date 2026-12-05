"""Unit tests for the Python reference chain (docs/design/08 section 1, Python unit layer)."""
import hashlib

import numpy as np
import pytest

from towline.ambiguity import PORT, STARBOARD, UNRESOLVED, Resolver
from towline.beamform import Beamformer
from towline.config import DEFAULT
from towline.detect import Detection, detect_frame, flatness
from towline.geometry import MovingSource, Turn, VesselTrack, cone_side, emission_delay
from towline.sources import band_power
from towline.simulate import simulate
from towline.track import CONFIRMED, Tracker

ARR, PROC = DEFAULT.array, DEFAULT.proc


# ---------------------------------------------------------------- geometry
@pytest.mark.parametrize("heading,vec,cone,side", [
    (0.0, (0.0, 1.0), 0.0, None),          # dead ahead
    (0.0, (1.0, 0.0), 90.0, STARBOARD),    # east of a north-going array
    (0.0, (-1.0, 0.0), 90.0, PORT),
    (90.0, (0.0, 1.0), 90.0, PORT),        # north of an east-going array
    (0.0, (-1.0, 1.0), 45.0, PORT),
])
def test_cone_and_side(heading, vec, cone, side):
    c, s = cone_side(heading, np.array(vec))
    assert c == pytest.approx(cone, abs=1e-9)
    if side is not None:
        assert s == side


def test_vessel_turn_heading_and_position():
    v = VesselTrack(3.0, 0.0, [Turn(10.0, 45.0, 3.0)], t_start=-1.0, t_end=40.0)
    assert v.heading(np.array([5.0, 17.5, 30.0])) == pytest.approx([0.0, 22.5, 45.0])
    assert v.position(np.array([0.0]))[0] == pytest.approx([0.0, 0.0], abs=1e-9)
    assert v.position(np.array([10.0]))[0] == pytest.approx([0.0, 30.0], abs=1e-6)


def test_emission_delay_includes_source_motion():
    src = MovingSource(0.0, 3000.0, 0.0, -10.0)       # approaching at 10 m/s
    tau = emission_delay(src, np.zeros((1, 2)), np.array([0.0]), 1500.0)[0]
    # Emitted at -tau from y = 3000 + 10 tau: tau = (3000 + 10 tau) / 1500.
    # Fixed-point iteration converges by a factor v/c per step; 0.1 us is ~1/1000 of a sample.
    assert tau == pytest.approx(3000.0 / 1490.0, abs=1e-7)


# ---------------------------------------------------------------- beamformer
def plane_wave(theta_deg: float, seconds: float = 2.0, rms_counts: float = 2000.0, seed: int = 0) -> np.ndarray:
    """Broadband plane wave from cone angle theta, with exact fractional delays (FFT phase shift)."""
    rng = np.random.default_rng(seed)
    n = int(seconds * PROC.fs_hz)
    s = rng.standard_normal(n)
    f = np.fft.rfftfreq(n, 1.0 / PROC.fs_hz)
    S = np.fft.rfft(s)
    tau = np.arange(ARR.n_elements) * ARR.spacing_m * np.cos(np.radians(theta_deg)) / ARR.sound_speed_mps
    x = np.fft.irfft(S[None, :] * np.exp(-2j * np.pi * f[None, :] * tau[:, None]), n).T
    return np.round(x / x.std() * rms_counts).astype(np.int16)


def run_frames(samples):
    bf = Beamformer()
    frames, power, bins = next(bf.process(samples))
    return power, bins


@pytest.mark.parametrize("theta", [25.0, 37.3, 61.0, 90.0, 118.6, 155.0])
def test_plane_wave_bearing(theta):
    power, bins = run_frames(plane_wave(theta))
    errs = []
    for f in range(len(power)):
        _, dets = detect_frame(power[f], bins[f], PROC)
        errs.append(dets[0].theta_deg - theta)
    assert np.max(np.abs(errs)) <= 0.2


def test_white_noise_normalisation():
    rng = np.random.default_rng(1)
    sigma = 1000.0
    x = np.round(rng.standard_normal((4 * PROC.fs_hz, ARR.n_elements)) * sigma).astype(np.int16)
    power, _ = run_frames(x)
    expected = 10 * np.log10((sigma / 32768.0) ** 2)
    assert np.mean(power) == pytest.approx(expected, abs=0.5)


# ---------------------------------------------------------------- detector
def test_flatness_white_vs_tonal():
    rng = np.random.default_rng(2)
    white = rng.exponential(size=154)
    assert 0.45 < flatness(white) < 0.65
    tonal = np.full(154, 0.01)
    tonal[[20, 40, 60]] = 50.0
    assert flatness(tonal) < 0.2


def test_detector_threshold_and_order():
    p = np.full(91, -40.0)
    p[20], p[60] = -35.0, -30.0      # 5 and 10 dB peaks
    p[80] = -38.0                    # 2 dB: below threshold
    floor, dets = detect_frame(p, np.ones((91, 154)), PROC)
    assert floor == pytest.approx(-40.0)
    assert [d.beam for d in dets] == [60, 20]


# ---------------------------------------------------------------- tracker
def det(theta, flat=0.5):
    return Detection(theta_deg=theta, excess_db=6.0, flatness=flat, beam=int(theta // 2))


def test_tracker_confirms_and_follows_constant_rate():
    trk = Tracker(DEFAULT.tracker, PROC.dt_s)
    rng = np.random.default_rng(3)
    for f in range(300):
        truth = 60.0 + 2.0 * f * PROC.dt_s           # 2 deg/s, like a turn
        trk.step(f, [det(truth + rng.normal(0, 1.0))])
    (t,) = trk.tracks
    assert t.status == CONFIRMED
    assert t.x[0] == pytest.approx(60.0 + 2.0 * 299 * PROC.dt_s, abs=1.0)
    assert t.x[1] == pytest.approx(2.0, abs=0.5)


def test_tracker_drops_isolated_noise_and_coasts_confirmed():
    trk = Tracker(DEFAULT.tracker, PROC.dt_s)
    trk.step(0, [det(120.0)])                          # one-off spike
    for f in range(1, 12):
        trk.step(f, [])
    assert trk.tracks == []
    for f in range(12, 40):
        trk.step(f, [det(80.0)])
    coast = int(round(DEFAULT.tracker.confirmed_coast_s / PROC.dt_s))
    for f in range(40, 40 + coast):
        trk.step(f, [])
    assert len(trk.tracks) == 1                        # still coasting at the limit
    trk.step(40 + coast, [])
    assert trk.tracks == []


# ---------------------------------------------------------------- resolver
def synthetic_resolver_run(turn: bool, true_bearing=320.0):
    dt = PROC.dt_s
    res = Resolver(DEFAULT.resolver, dt)
    out = None
    for f in range(int(120 / dt)):
        t = f * dt
        heading = min(max((t - 40.0) * 3.0, 0.0), 45.0) if turn else 0.0
        rel = (true_bearing - heading + 180.0) % 360.0 - 180.0
        theta = abs(rel)
        out = res.step(f, heading, [{"id": 1, "status": CONFIRMED, "theta_deg": theta, "updated": int(f % 3 == 0)}])
    return out[0]


def test_resolver_picks_port_after_turn():
    s = synthetic_resolver_run(turn=True)
    assert s["side"] == PORT
    assert s["bearing_port_deg"] == pytest.approx(320.0, abs=0.5)


def test_resolver_stays_unresolved_on_straight_course():
    assert synthetic_resolver_run(turn=False)["side"] == UNRESOLVED


# ---------------------------------------------------------------- simulator
SHORT = {"name": "short", "duration_s": 6, "vessel": {"speed_mps": 3.0, "heading_deg": 0.0},
         "sources": [{"name": "ship", "kind": "ship", "bearing_deg": 250.0, "range_m": 2000.0,
                      "course_deg": 0.0, "speed_mps": 5.0, "snr_db": -6.0}]}


def test_simulation_is_reproducible():
    a = simulate(SHORT, seed=7).samples
    b = simulate(SHORT, seed=7).samples
    c = simulate(SHORT, seed=8).samples
    assert hashlib.sha256(a.tobytes()).digest() == hashlib.sha256(b.tobytes()).digest()
    assert not np.array_equal(a, c)


def test_simulated_snr_matches_request():
    with_src = simulate(SHORT, seed=3).samples.astype(float)
    quiet = dict(SHORT, sources=[dict(SHORT["sources"][0], snr_db=-200.0)])
    ambient = simulate(quiet, seed=3).samples.astype(float)
    sig = with_src - ambient
    snr = 10 * np.log10(np.mean([band_power(sig[:, e], PROC.fs_hz, PROC.f_lo_hz, PROC.f_hi_hz) for e in (0, 7, 15)])
                        / np.mean([band_power(ambient[:, e], PROC.fs_hz, PROC.f_lo_hz, PROC.f_hi_hz) for e in (0, 7, 15)]))
    assert snr == pytest.approx(-6.0, abs=0.5)


def test_truth_side_and_cone_for_demo_geometry():
    rec = simulate(SHORT, seed=0)
    assert np.all(rec.truth["ship_side"] == PORT)
    assert np.all(np.abs(rec.truth["ship_cone_deg"] - 110.0) < 6.0)
