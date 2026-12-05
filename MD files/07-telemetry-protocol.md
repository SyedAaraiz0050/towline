# 07 — Telemetry protocol

The wet end sends processed results to the dry end over a serial link, budgeted as RS-485 at 115 200 baud. The protocol must survive noise on a long cable, recover after a lost byte without restarting, and fit the link with margin.

## Framing

```
wire:     COBS( payload ‖ CRC16 ) ‖ 0x00
payload:  header (8 B) ‖ body
header:   version u8 = 1 | type u8 | seq u16 | frame u32
```

- **COBS** (Consistent Overhead Byte Stuffing) removes every zero byte from the encoded frame, so `0x00` can only mean "end of frame". A receiver that joins mid-stream, or loses bytes, discards everything up to the next `0x00` and is synchronised again. Overhead is 1 byte per 254, plus the delimiter.
- **CRC-16/CCITT-FALSE** (poly 0x1021, init 0xFFFF, no reflection, no final XOR), appended little-endian. Check value for ASCII "123456789" is `0x29B1`.
- **seq** increments per message, wrapping at 65 535, so the receiver can count lost messages. **frame** is the processing frame index the message describes.
- All multi-byte fields are little-endian. Angles are in 0.01° units.

## Messages

| Type | Name | Body | Size (B) |
|---|---|---|---|
| 0x01 | BEAMS | `floor_cdb i16` (0.01 dB), `n u8` (=91), then `n × u8` excess above floor in 0.25 dB steps (0–63.75 dB, clamped) | 102 |
| 0x02 | TRACKS | `n u8`, then per track: `id u16, flags u8 (bit0 confirmed, bit1 tonal, bit2 updated this frame), theta u16, rate i16 (0.01°/s), sigma u16, flatness u8 (×255), age u16 (frames)` | 9 + 12·n ≤ 105 |
| 0x03 | DETECTIONS | `n u8`, then per detection: `theta u16, excess u8 (0.25 dB), flatness u8` | 9 + 4·n ≤ 25 |
| 0x04 | STATUS (every 16th frame) | `frames u32, clipped u32, overruns u16, insn_last u32, insn_max u32` | 26 |

Each frame emits BEAMS, DETECTIONS and TRACKS in that order; STATUS follows every 16th frame.

## Bandwidth budget

| Message | Wire bytes (worst case) | Per frame |
|---|---|---|
| BEAMS | 102 + 2 CRC + 1 COBS + 1 delimiter | 106 |
| TRACKS (8 tracks) | 105 + 4 | 109 |
| DETECTIONS (4) | 25 + 4 | 29 |
| STATUS (1 in 16) | 30 / 16 | 2 |
| **Total** | | **246 B × 15.625 frames/s ≈ 3.85 kB/s** |

A UART byte costs 10 bit times, so 115 200 baud carries 11.5 kB/s. Worst-case use is 33 %, inside TEL-2's 50 % margin. Raw samples, by comparison, would need 256 kB/s, which is why beamforming lives on the wet end.

## Receiver behaviour (topside)

1. Accumulate bytes until `0x00`. Discard empty frames.
2. COBS-decode; on a decoding error, count it and drop the frame.
3. Check the CRC; on mismatch, count it and drop the frame.
4. Check the version; unknown versions are dropped and counted, unknown types are ignored, so the protocol can grow.
5. Track gaps in `seq` as lost messages.

The fuzz test flips random bits in a recorded stream and checks that the decoder never raises, that every corrupted frame is rejected, and that it resynchronises on the next delimiter.
