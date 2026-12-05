"""Source waveform generators: humpback-like song, ship cavitation noise, ambient noise.

All generators run at the processing sample rate and keep their content below
3.6 kHz, so the simulator can upsample them without aliasing.
"""
from __future__ import annotations

import numpy as np
from scipy.signal.windows import tukey

MAX_CONTENT_HZ = 3600.0


def pink_noise(n: int, rng: np.random.Generator, fs: float, f_min_hz: float = 20.0) -> np.ndarray:
    """Gaussian noise with a 1/f power spectrum (flat below ``f_min_hz``), unit variance."""
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    f = np.fft.rfftfreq(n, 1.0 / fs)
    shape = 1.0 / np.sqrt(np.maximum(f, f_min_hz))
    shape[f > MAX_CONTENT_HZ] = 0.0
    shape[0] = 0.0
    x = np.fft.irfft(spec * shape, n)
    return x / np.std(x)


def band_power(x: np.ndarray, fs: float, f_lo: float, f_hi: float) -> float:
    """Mean power of the part of ``x`` between ``f_lo`` and ``f_hi`` (Parseval)."""
    x = np.asarray(x, dtype=float)
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / fs)
    sel = (f >= f_lo) & (f <= f_hi)
    return float(2.0 * np.sum(np.abs(spec[sel]) ** 2) / len(x) ** 2)


def _unit(fs: float, f_start: float, f_end: float, duration: float) -> np.ndarray:
    n = int(round(duration * fs))
    t = np.arange(n) / fs
    # Smooth glide between start and end frequencies (raised-cosine trajectory).
    f0 = f_start + (f_end - f_start) * 0.5 * (1.0 - np.cos(np.pi * t / duration))
    phase = 2.0 * np.pi * np.cumsum(f0) / fs
    out = np.zeros(n)
    for h, amp in ((1, 1.0), (2, 0.5), (3, 0.25)):
        if h * max(f_start, f_end) < MAX_CONTENT_HZ:
            out += amp * np.sin(h * phase)
    return out * tukey(n, 0.3)


def humpback_song(duration_s: float, fs: float, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Repeated phrases of frequency-modulated harmonic units.

    Returns the waveform and a boolean mask that is True while a unit is sounding.
    """
    n_total = int(round(duration_s * fs))
    x = np.zeros(n_total)
    active = np.zeros(n_total, dtype=bool)

    n_units = int(rng.integers(4, 7))
    phrase = []
    for _ in range(n_units):
        f_start = rng.uniform(300.0, 700.0)
        f_end = f_start * rng.uniform(0.7, 1.4)
        phrase.append((f_start, f_end, rng.uniform(0.6, 2.5), rng.uniform(0.4, 2.0)))

    t = rng.uniform(0.5, 2.0)
    while t < duration_s:
        for f_start, f_end, dur, gap in phrase:
            jitter = rng.uniform(0.95, 1.05)
            unit = _unit(fs, f_start * jitter, f_end * jitter, dur)
            i0 = int(round(t * fs))
            i1 = min(i0 + len(unit), n_total)
            if i0 >= n_total:
                break
            x[i0:i1] += unit[: i1 - i0]
            active[i0:i1] = True
            t += dur + gap
        t += rng.uniform(4.0, 8.0)
    return x, active


def ship_noise(n: int, fs: float, rng: np.random.Generator,
               blade_rate_hz: float = 8.0, depth: float = 0.3) -> np.ndarray:
    """Broadband 1/f noise amplitude-modulated at the blade rate, as propeller cavitation is."""
    t = np.arange(n) / fs
    carrier = pink_noise(n, rng, fs)
    return carrier * (1.0 + depth * np.sin(2.0 * np.pi * blade_rate_hz * t + rng.uniform(0, 2 * np.pi)))
