/* Telemetry: CRC-16/CCITT-FALSE, COBS framing and message encoders (docs/design/07). */
#include <math.h>

#include "tl_internal.h"

#define PROTO_VERSION 1u
#define MSG_BEAMS 0x01u
#define MSG_TRACKS 0x02u
#define MSG_DETECTIONS 0x03u
#define MSG_STATUS 0x04u
#define STATUS_EVERY 16u
#define PAYLOAD_MAX 160u

uint16_t tl_crc16(const uint8_t *data, size_t n)
{
    uint16_t crc = 0xFFFFu;
    for (size_t i = 0u; i < n; ++i) {
        crc = (uint16_t)(crc ^ (uint16_t)((uint16_t)data[i] << 8));
        for (unsigned b = 0u; b < 8u; ++b) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

size_t tl_cobs_encode(const uint8_t *in, size_t n, uint8_t *out, size_t cap)
{
    size_t code_pos = 0u;
    size_t w = 1u;
    uint8_t code = 1u;
    if (cap < n + n / 254u + 2u) {
        return 0u;
    }
    for (size_t i = 0u; i < n; ++i) {
        if (in[i] == 0u) {
            out[code_pos] = code;
            code_pos = w++;
            code = 1u;
        } else {
            out[w++] = in[i];
            if (++code == 0xFFu) {
                out[code_pos] = code;
                code_pos = w++;
                code = 1u;
            }
        }
    }
    out[code_pos] = code;
    return w;
}

size_t tl_cobs_decode(const uint8_t *in, size_t n, uint8_t *out, size_t cap)
{
    size_t r = 0u;
    size_t w = 0u;
    while (r < n) {
        const uint8_t code = in[r++];
        if (code == 0u) {
            return 0u;
        }
        for (uint8_t i = 1u; i < code; ++i) {
            if (r >= n || w >= cap || in[r] == 0u) {
                return 0u;
            }
            out[w++] = in[r++];
        }
        if (code != 0xFFu && r < n) {
            if (w >= cap) {
                return 0u;
            }
            out[w++] = 0u;
        }
    }
    return w;
}

static int32_t round_clamp(float v, int32_t lo, int32_t hi)
{
    const float r = (v >= 0.0f) ? floorf(v + 0.5f) : -floorf(-v + 0.5f);
    if (r <= (float)lo) { return lo; }
    if (r >= (float)hi) { return hi; }
    return (int32_t)r;
}

static size_t put_u8(uint8_t *p, size_t w, uint32_t v)
{
    p[w] = (uint8_t)(v & 0xFFu);
    return w + 1u;
}

static size_t put_u16(uint8_t *p, size_t w, uint32_t v)
{
    p[w] = (uint8_t)(v & 0xFFu);
    p[w + 1u] = (uint8_t)((v >> 8) & 0xFFu);
    return w + 2u;
}

static size_t put_u32(uint8_t *p, size_t w, uint32_t v)
{
    w = put_u16(p, w, v & 0xFFFFu);
    return put_u16(p, w, v >> 16);
}

static size_t header(tl_engine_t *e, uint8_t *p, uint32_t type)
{
    size_t w = 0u;
    w = put_u8(p, w, PROTO_VERSION);
    w = put_u8(p, w, type);
    w = put_u16(p, w, e->seq);
    e->seq = (uint16_t)(e->seq + 1u);
    return put_u32(p, w, e->out.frame);
}

/* Append CRC, COBS-encode into out at offset, add the 0x00 delimiter. Returns new offset or 0. */
static size_t emit(uint8_t *payload, size_t n, uint8_t *out, size_t off, size_t cap)
{
    size_t enc;
    const uint16_t crc = tl_crc16(payload, n);
    n = put_u16(payload, n, crc);
    if (off >= cap) {
        return 0u;
    }
    enc = tl_cobs_encode(payload, n, out + off, cap - off);
    if (enc == 0u || off + enc >= cap) {
        return 0u;
    }
    out[off + enc] = 0u;
    return off + enc + 1u;
}

size_t tl_encode(tl_engine_t *e, uint8_t *out, size_t cap)
{
    const tl_frame_t *o = &e->out;
    uint8_t p[PAYLOAD_MAX];
    size_t off = 0u;
    size_t w;

    /* BEAMS */
    w = header(e, p, MSG_BEAMS);
    w = put_u16(p, w, (uint32_t)(uint16_t)(int16_t)round_clamp(o->floor_db * 100.0f, -32768, 32767));
    w = put_u8(p, w, TL_N_BEAMS);
    for (unsigned b = 0u; b < (unsigned)TL_N_BEAMS; ++b) {
        w = put_u8(p, w, (uint32_t)round_clamp((o->beams_db[b] - o->floor_db) * 4.0f, 0, 255));
    }
    off = emit(p, w, out, off, cap);
    if (off == 0u) { return 0u; }

    /* DETECTIONS */
    w = header(e, p, MSG_DETECTIONS);
    w = put_u8(p, w, o->n_det);
    for (unsigned j = 0u; j < o->n_det; ++j) {
        w = put_u16(p, w, (uint32_t)round_clamp(o->det[j].theta_deg * 100.0f, 0, 65535));
        w = put_u8(p, w, (uint32_t)round_clamp(o->det[j].excess_db * 4.0f, 0, 255));
        w = put_u8(p, w, (uint32_t)round_clamp(o->det[j].flatness * 255.0f, 0, 255));
    }
    off = emit(p, w, out, off, cap);
    if (off == 0u) { return 0u; }

    /* TRACKS */
    w = header(e, p, MSG_TRACKS);
    w = put_u8(p, w, o->n_tracks);
    for (unsigned i = 0u; i < o->n_tracks; ++i) {
        const tl_track_t *t = &o->tracks[i];
        const uint32_t flags = (t->status == (uint8_t)TL_CONFIRMED ? 1u : 0u)
            | (t->flatness < TL_TRK_TONAL_THRESHOLD ? 2u : 0u)
            | (t->updated ? 4u : 0u);
        w = put_u16(p, w, t->id);
        w = put_u8(p, w, flags);
        w = put_u16(p, w, (uint32_t)round_clamp(t->x[0] * 100.0f, 0, 65535));
        w = put_u16(p, w, (uint32_t)(uint16_t)(int16_t)round_clamp(t->x[1] * 100.0f, -32768, 32767));
        w = put_u16(p, w, (uint32_t)round_clamp(sqrtf(t->P[0][0]) * 100.0f, 0, 65535));
        w = put_u8(p, w, (uint32_t)round_clamp(t->flatness * 255.0f, 0, 255));
        w = put_u16(p, w, t->age > 65535u ? 65535u : t->age);
    }
    off = emit(p, w, out, off, cap);
    if (off == 0u) { return 0u; }

    /* STATUS, once every STATUS_EVERY frames */
    if ((o->frame + 1u) % STATUS_EVERY == 0u) {
        w = header(e, p, MSG_STATUS);
        w = put_u32(p, w, e->stats.frames);
        w = put_u32(p, w, e->stats.clipped);
        w = put_u16(p, w, e->stats.overruns);
        w = put_u32(p, w, e->stats.insn_last);
        w = put_u32(p, w, e->stats.insn_max);
        off = emit(p, w, out, off, cap);
    }
    return off;
}
