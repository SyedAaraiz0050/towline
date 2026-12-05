"""Telemetry decoder tests (TEL-1, TOP-1): CRC, COBS, and resynchronisation under bit errors."""
import struct

import numpy as np

from towline.telemetry import BEAMS, VERSION, cobs_decode, cobs_encode, crc16, decode_stream


def frame(payload: bytes) -> bytes:
    raw = payload + struct.pack("<H", crc16(payload))
    return cobs_encode(raw) + b"\x00"


def beams_payload(seq: int, frame_idx: int, rng) -> bytes:
    excess = rng.integers(0, 256, size=91, dtype=np.uint8).tobytes()
    return struct.pack("<BBHIhB", VERSION, BEAMS, seq, frame_idx, -3978, 91) + excess


def test_crc_check_value():
    assert crc16(b"123456789") == 0x29B1


def test_cobs_vectors_match_c_core():
    assert cobs_encode(b"\x00") == b"\x01\x01"
    assert cobs_encode(b"\x11\x22\x00\x33") == b"\x03\x11\x22\x02\x33"


def test_cobs_round_trip_has_no_zeros():
    rng = np.random.default_rng(0)
    for n in [1, 2, 253, 254, 255, 509, 600]:
        data = bytes(rng.choice([0, 1, 7, 255], size=n).astype(np.uint8))
        enc = cobs_encode(data)
        assert 0 not in enc
        assert cobs_decode(enc) == data


def test_clean_stream_decodes_every_message():
    rng = np.random.default_rng(1)
    stream = b"".join(frame(beams_payload(i, i, rng)) for i in range(50))
    msgs, stats = decode_stream(stream)
    assert [m.seq for m in msgs] == list(range(50))
    assert stats.crc_errors == stats.cobs_errors == stats.lost == 0
    assert msgs[0].body["floor_db"] == -39.78


def test_bit_errors_are_rejected_and_decoder_resynchronises():
    rng = np.random.default_rng(2)
    payloads = [beams_payload(i, i, rng) for i in range(400)]
    clean = [frame(p) for p in payloads]
    stream = bytearray(b"".join(clean))
    flips = rng.choice(len(stream) * 8, size=60, replace=False)
    for bit in flips:
        stream[bit // 8] ^= 1 << (bit % 8)
    msgs, stats = decode_stream(bytes(stream))         # must not raise
    good = {i: p for i, p in enumerate(payloads)}
    for m in msgs:                                     # everything accepted is exactly what was sent
        assert m.seq in good
        ref = struct.unpack_from("<BBHIhB", good[m.seq])
        assert (m.seq, m.frame) == (ref[2], ref[3])
    assert len(msgs) >= 400 - 2 * 60                   # each flip damages at most two frames
    assert len(msgs) < 400
