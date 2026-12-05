"""Run the Cortex-M4F firmware under QEMU and compare it with the host build.

    python -m towline.qemu run RECORDING_DIR [--elf PATH]        -> RECORDING_DIR/firmware/{telemetry.bin, qemu.log}
    python -m towline.qemu check [--elf PATH] [--host-exe PATH]  QEMU vs host telemetry on the golden excerpt
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .telemetry import BEAMS, DETECTIONS, TRACKS, by_frame, decode_stream

ROOT = Path(__file__).resolve().parent.parent
ELF = ROOT / "firmware" / "build" / "towline.elf"
HOST_EXE = ROOT / "firmware" / "build" / ("towline_host.exe" if os.name == "nt" else "towline_host")
EXCERPT = ROOT / "firmware" / "tests" / "golden" / "demo_turn_excerpt" / "input.wav"


def qemu_binary() -> str:
    for cand in (os.environ.get("TOWLINE_QEMU"), shutil.which("qemu-system-arm"),
                 r"C:\Program Files\qemu\qemu-system-arm.exe"):
        if cand and Path(cand).exists():
            return cand
    raise FileNotFoundError("qemu-system-arm not found; set TOWLINE_QEMU")


def run_firmware(wav: Path, elf: Path = ELF, timeout_s: float = 900.0) -> tuple[bytes, str]:
    """Run the firmware on a 16-channel WAV. Returns (telemetry bytes, semihosting log)."""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(wav, Path(tmp) / "input.wav")
        cmd = [qemu_binary(), "-M", "mps2-an386", "-display", "none", "-monitor", "none",
               "-semihosting-config", "enable=on,target=native", "-icount", "shift=0",
               "-serial", "file:telemetry.bin", "-kernel", str(Path(elf).resolve())]
        p = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=timeout_s)
        if p.returncode != 0:
            raise RuntimeError(f"QEMU exited {p.returncode}: {p.stdout}{p.stderr}")
        return (Path(tmp) / "telemetry.bin").read_bytes(), p.stdout + p.stderr


def run_host(wav: Path, exe: Path = HOST_EXE) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(Path(exe).resolve()), str(wav), tmp], check=True, capture_output=True)
        return (Path(tmp) / "telemetry.bin").read_bytes()


def compare_streams(host: bytes, target: bytes) -> dict:
    """Decoded field-by-field comparison; quantised fields may differ by at most one LSB."""
    mh, sh = decode_stream(host)
    mt, st = decode_stream(target)
    fh, ft = by_frame(mh), by_frame(mt)
    rep = {"frames_host": len(fh), "frames_target": len(ft), "decode_errors": st.crc_errors + st.cobs_errors,
           "beam_lsb_max": 0, "det_mismatch_frames": 0, "det_theta_max_deg": 0.0,
           "track_mismatch_frames": 0, "track_theta_max_deg": 0.0}
    for f in fh:
        a, b = fh[f], ft.get(f)
        if b is None or any(k not in b for k in (BEAMS, DETECTIONS, TRACKS)):
            rep["track_mismatch_frames"] += 1
            continue
        rep["beam_lsb_max"] = max(rep["beam_lsb_max"], max(
            round(abs(x - y) * 4) for x, y in zip(a[BEAMS].body["excess_db"], b[BEAMS].body["excess_db"])))
        da, db = a[DETECTIONS].body["detections"], b[DETECTIONS].body["detections"]
        if len(da) != len(db):
            rep["det_mismatch_frames"] += 1
        else:
            for x, y in zip(da, db):
                rep["det_theta_max_deg"] = max(rep["det_theta_max_deg"], abs(x["theta_deg"] - y["theta_deg"]))
        ta, tb = a[TRACKS].body["tracks"], b[TRACKS].body["tracks"]
        if [(t["id"], t["status"]) for t in ta] != [(t["id"], t["status"]) for t in tb]:
            rep["track_mismatch_frames"] += 1
        else:
            for x, y in zip(ta, tb):
                rep["track_theta_max_deg"] = max(rep["track_theta_max_deg"], abs(x["theta_deg"] - y["theta_deg"]))
    rep["pass"] = bool(rep["frames_host"] == rep["frames_target"] and rep["decode_errors"] == 0
                       and rep["beam_lsb_max"] <= 1 and rep["det_mismatch_frames"] == 0
                       and rep["det_theta_max_deg"] <= 0.011 and rep["track_mismatch_frames"] == 0
                       and rep["track_theta_max_deg"] <= 0.011)
    return rep


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="towline.qemu")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("dir", type=Path)
    r.add_argument("--elf", type=Path, default=ELF)
    c = sub.add_parser("check")
    c.add_argument("--elf", type=Path, default=ELF)
    c.add_argument("--host-exe", type=Path, default=HOST_EXE)
    c.add_argument("--wav", type=Path, default=EXCERPT)
    a = p.parse_args(argv)
    if a.cmd == "run":
        tel, log = run_firmware(a.dir / "array.wav", a.elf)
        out = a.dir / "firmware"
        out.mkdir(exist_ok=True)
        (out / "telemetry.bin").write_bytes(tel)
        (out / "qemu.log").write_text(log, encoding="utf-8")
        print(log.strip())
        print(f"telemetry -> {out / 'telemetry.bin'} ({len(tel)} bytes)")
        return 0
    rep = compare_streams(run_host(a.wav, a.host_exe), run_firmware(a.wav, a.elf)[0])
    print(" ".join(f"{k}={v}" for k, v in rep.items()))
    return 0 if rep["pass"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
