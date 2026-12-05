"""Topside telemetry decoder (docs/design/07): COBS framing, CRC-16/CCITT-FALSE, message codecs."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

VERSION = 1
BEAMS, TRACKS, DETECTIONS, STATUS = 0x01, 0x02, 0x03, 0x04


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def cobs_encode(data: bytes) -> bytes:
    out, block = bytearray(), bytearray()
    for b in data:
        if b == 0:
            out += bytes([len(block) + 1]) + block
            block.clear()
        else:
            block.append(b)
            if len(block) == 254:
                out += b"\xff" + block
                block.clear()
    out += bytes([len(block) + 1]) + block
    return bytes(out)


def cobs_decode(data: bytes) -> bytes:
    out, i, n = bytearray(), 0, len(data)
    while i < n:
        code = data[i]
        end = i + code
        if code == 0 or end > n:
            raise ValueError("bad COBS")
        out += data[i + 1:end]
        i = end
        if code != 0xFF and i < n:
            out.append(0)
    return bytes(out)


@dataclass
class Message:
    type: int
    seq: int
    frame: int
    body: dict


@dataclass
class DecodeStats:
    frames: int = 0
    cobs_errors: int = 0
    crc_errors: int = 0
    version_errors: int = 0
    unknown_types: int = 0
    lost: int = 0
    last_seq: int | None = None


def _parse(payload: bytes) -> Message:
    ver, typ, seq, frame = struct.unpack_from("<BBHI", payload, 0)
    b, o = {}, 8
    if typ == BEAMS:
        floor_cdb, n = struct.unpack_from("<hB", payload, o)
        o += 3
        b = {"floor_db": floor_cdb / 100.0, "excess_db": [v / 4.0 for v in payload[o:o + n]]}
    elif typ == DETECTIONS:
        n = payload[o]
        o += 1
        dets = []
        for _ in range(n):
            th, ex, fl = struct.unpack_from("<HBB", payload, o)
            o += 4
            dets.append({"theta_deg": th / 100.0, "excess_db": ex / 4.0, "flatness": fl / 255.0})
        b = {"detections": dets}
    elif typ == TRACKS:
        n = payload[o]
        o += 1
        trks = []
        for _ in range(n):
            tid, flags, th, rate, sig, fl, age = struct.unpack_from("<HBHhHBH", payload, o)
            o += 12
            trks.append({"id": tid, "status": flags & 1, "tonal": (flags >> 1) & 1, "updated": (flags >> 2) & 1,
                         "theta_deg": th / 100.0, "rate_dps": rate / 100.0, "sigma_deg": sig / 100.0,
                         "flatness": fl / 255.0, "age": age})
        b = {"tracks": trks}
    elif typ == STATUS:
        frames, clipped, overruns, insn_last, insn_max = struct.unpack_from("<IIHII", payload, o)
        b = {"frames": frames, "clipped": clipped, "overruns": overruns, "insn_last": insn_last, "insn_max": insn_max}
    return Message(typ, seq, frame, b)


@dataclass
class Decoder:
    """Streaming decoder: feed bytes in any chunking; complete, valid messages come out."""
    stats: DecodeStats = field(default_factory=DecodeStats)
    _buf: bytearray = field(default_factory=bytearray)

    def feed(self, data: bytes) -> list[Message]:
        out = []
        for byte in data:
            if byte != 0:
                self._buf.append(byte)
                continue
            frame, self._buf = bytes(self._buf), bytearray()
            if not frame:
                continue
            self.stats.frames += 1
            try:
                raw = cobs_decode(frame)
            except ValueError:
                self.stats.cobs_errors += 1
                continue
            if len(raw) < 10 or crc16(raw[:-2]) != struct.unpack("<H", raw[-2:])[0]:
                self.stats.crc_errors += 1
                continue
            payload = raw[:-2]
            if payload[0] != VERSION:
                self.stats.version_errors += 1
                continue
            if payload[1] not in (BEAMS, TRACKS, DETECTIONS, STATUS):
                self.stats.unknown_types += 1
                continue
            try:
                msg = _parse(payload)
            except struct.error:
                self.stats.crc_errors += 1
                continue
            if self.stats.last_seq is not None:
                self.stats.lost += (msg.seq - self.stats.last_seq - 1) % 65536
            self.stats.last_seq = msg.seq
            out.append(msg)
        return out


def decode_stream(data: bytes) -> tuple[list[Message], DecodeStats]:
    d = Decoder()
    return d.feed(data), d.stats


def by_frame(messages: list[Message]) -> dict[int, dict[int, Message]]:
    out: dict[int, dict[int, Message]] = {}
    for m in messages:
        out.setdefault(m.frame, {})[m.type] = m
    return out
