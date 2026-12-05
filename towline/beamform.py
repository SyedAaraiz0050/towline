"""Frequency-domain conventional (delay-and-sum) beamformer — the reference definition.

    B(theta, k) = sum_n a_n X_n[k] exp(+j 2 pi f_k n d cos(theta) / c)
    P(theta)    = sum_k |B(theta, k)|^2 / (K * sum w^2 * sum a^2)

See ``docs/design/04-signal-processing-design.md`` section 3. Computed in float64 with the
exact exponential so it can act as the oracle for the float32 C core.
"""
from __future__ import annotations

from collections.abc import Iterator

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .config import DEFAULT, Config, hamming_shading, hann_window

FULL_SCALE = 32768.0
EPS = 1e-30


class Beamformer:
    def __init__(self, cfg: Config = DEFAULT):
        self.cfg = cfg
        arr, proc = cfg.array, cfg.proc
        self.window = hann_window(proc.nfft)
        self.shading = hamming_shading(arr.n_elements)
        self.bins = np.arange(proc.bin_lo, proc.bin_hi + 1)
        self.freqs = self.bins * proc.df_hz
        self.thetas = proc.thetas_deg
        n = np.arange(arr.n_elements)
        cos_t = np.cos(np.radians(self.thetas))
        phase = (2.0 * np.pi * self.freqs[None, :, None] * n[None, None, :] * arr.spacing_m
                 * cos_t[:, None, None] / arr.sound_speed_mps)
        # steer[b, k, n]: shading times the phase that undoes element n's delay.
        self.steer = self.shading[None, None, :] * np.exp(1j * phase)
        self.norm = len(self.bins) * np.sum(self.window ** 2) * np.sum(self.shading ** 2)

    def spectra(self, samples: np.ndarray, frames: np.ndarray) -> np.ndarray:
        """In-band spectra, shape (len(frames), K, N), for int16 samples of shape (n, N)."""
        proc = self.cfg.proc
        x = samples.astype(np.float64) / FULL_SCALE
        win = sliding_window_view(x, proc.nfft, axis=0)[:: proc.hop]  # (F_all, N, nfft)
        seg = win[frames] * self.window[None, None, :]
        spec = np.fft.rfft(seg, axis=-1)[:, :, self.bins]               # (F, N, K)
        return spec.transpose(0, 2, 1)

    def beam_bins(self, spec: np.ndarray) -> np.ndarray:
        """Per-bin beam power |B|^2, shape (F, n_beams, K)."""
        # Batched over bins: (K, F, N) @ (K, N, B) -> (K, F, B)
        b = np.matmul(spec.transpose(1, 0, 2), self.steer.transpose(1, 2, 0))
        return (np.abs(b) ** 2).transpose(1, 2, 0)

    def process(self, samples: np.ndarray, chunk: int = 128) -> Iterator[tuple[np.ndarray, np.ndarray, np.ndarray]]:
        """Yield ``(frames, power_db (F, B), beam_bins (F, B, K))`` in chunks."""
        n_frames = self.cfg.proc.frame_count(len(samples))
        for start in range(0, n_frames, chunk):
            frames = np.arange(start, min(start + chunk, n_frames))
            bins = self.beam_bins(self.spectra(samples, frames))
            power = bins.sum(axis=-1) / self.norm
            yield frames, 10.0 * np.log10(power + EPS), bins
