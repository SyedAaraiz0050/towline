"""Recording I/O: ``array.wav`` (16-ch int16), ``truth.csv`` and ``meta.json``."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from .simulate import Recording


def save(rec: Recording, directory: str | Path) -> Path:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    wavfile.write(d / "array.wav", rec.fs, rec.samples)
    write_columns(d / "truth.csv", rec.truth)
    with open(d / "meta.json", "w", encoding="utf-8") as fh:
        json.dump(rec.meta, fh, indent=2)
    return d


def load(directory: str | Path) -> Recording:
    d = Path(directory)
    fs, samples = wavfile.read(d / "array.wav")
    truth = read_columns(d / "truth.csv")
    meta_path = d / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    return Recording(samples=samples, fs=int(fs), truth=truth, meta=meta)


def write_columns(path: Path, columns: dict[str, np.ndarray]) -> None:
    names = list(columns)
    rows = zip(*(np.asarray(columns[k]).tolist() for k in names))
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(names)
        for row in rows:
            w.writerow([f"{v:.6f}" if isinstance(v, float) else v for v in row])


def read_columns(path: Path) -> dict[str, np.ndarray]:
    with open(path, newline="", encoding="utf-8") as fh:
        r = csv.reader(fh)
        names = next(r)
        data = list(r)
    cols = {}
    for i, name in enumerate(names):
        values = [row[i] for row in data]
        try:
            arr = np.array(values, dtype=float)
            if np.all(arr == np.round(arr)) and not any("." in v for v in values):
                arr = arr.astype(int)
        except ValueError:
            arr = np.array(values)
        cols[name] = arr
    return cols
