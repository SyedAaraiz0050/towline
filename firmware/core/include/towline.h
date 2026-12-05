/* Towline core: passive towed-array beamformer, detector, tracker and telemetry encoder.
 *
 * Portable C99. No heap, no recursion, no I/O, no hardware access. All state lives in a
 * caller-allocated tl_engine_t. Design: docs/design/06-firmware-design.md.
 */
#ifndef TOWLINE_H
#define TOWLINE_H

#include <stddef.h>
#include <stdint.h>

#include "tl_params.h"

#define TL_TELEMETRY_MAX 512u   /* bytes produced by tl_encode() for one frame, worst case < 300 */

typedef enum {
    TL_OK = 0,
    TL_FRAME_READY = 1,
    TL_ERR_ARG = -1,
    TL_ERR_SPACE = -2
} tl_status_t;

enum { TL_TENTATIVE = 0, TL_CONFIRMED = 1 };

typedef struct {
    float theta_deg;
    float excess_db;
    float flatness;
    uint8_t beam;
} tl_detection_t;

typedef struct {
    uint16_t id;
    uint8_t status;      /* TL_TENTATIVE or TL_CONFIRMED */
    uint8_t updated;     /* 1 if a detection was assigned this frame */
    float x[2];          /* cone angle (deg), rate (deg/s) */
    float P[2][2];
    uint32_t hits;       /* bit history over the confirmation window */
    uint32_t misses;     /* consecutive frames without a detection */
    uint32_t age;        /* frames since creation */
    uint32_t last_update;
    float flatness;      /* smoothed spectral flatness */
} tl_track_t;

typedef struct {
    uint32_t frame;
    float floor_db;
    float beams_db[TL_N_BEAMS];
    uint8_t n_det;
    tl_detection_t det[TL_MAX_DETECTIONS];
    uint8_t n_tracks;
    tl_track_t tracks[TL_MAX_TRACKS];
} tl_frame_t;

typedef struct {
    uint32_t frames;
    uint32_t clipped;    /* samples at full scale, a proxy for ADC saturation */
    uint16_t overruns;   /* set by the platform layer if a block was missed */
    uint32_t insn_last;  /* work per frame as measured by the platform, 0 if unknown */
    uint32_t insn_max;
} tl_stats_t;

typedef struct tl_engine {
    /* sample window: previous and current hop, interleaved [sample][channel] */
    int16_t block[2][TL_HOP * TL_N_ELEM];
    uint8_t cur;
    uint32_t blocks_seen;

    /* constants built by tl_init */
    float hann[TL_NFFT];
    float tw_re[TL_NFFT / 2];
    float tw_im[TL_NFFT / 2];
    float shading[TL_N_ELEM];
    float beam_lo_re[TL_N_BEAMS];   /* element-step phasor at bin TL_BIN_LO */
    float beam_lo_im[TL_N_BEAMS];
    float beam_dk_re[TL_N_BEAMS];   /* its increment per bin */
    float beam_dk_im[TL_N_BEAMS];
    float norm;

    /* per-frame work */
    float fft_re[TL_NFFT];
    float fft_im[TL_NFFT];
    float spec_re[TL_N_ELEM][TL_N_BINS];   /* shaded in-band spectra */
    float spec_im[TL_N_ELEM][TL_N_BINS];
    float bin_pow[TL_N_BINS];

    /* tracker */
    tl_track_t tracks[TL_MAX_TRACKS];
    uint8_t n_tracks;
    uint16_t next_id;

    /* outputs */
    tl_frame_t out;
    tl_stats_t stats;
    uint16_t seq;
} tl_engine_t;

/* Build tables and reset all state. */
tl_status_t tl_init(tl_engine_t *e);

/* Feed one hop: TL_HOP samples x TL_N_ELEM channels, interleaved as a TDM ADC delivers them.
 * Returns TL_FRAME_READY when a full window was processed (from the second block on). */
tl_status_t tl_push_block(tl_engine_t *e, const int16_t *block);

/* Results of the most recent frame. */
const tl_frame_t *tl_frame(const tl_engine_t *e);

/* Telemetry for the most recent frame: COBS-framed messages (docs/design/07). Returns bytes written. */
size_t tl_encode(tl_engine_t *e, uint8_t *out, size_t cap);

/* Lower-level pieces, exposed for unit tests. */
void tl_fft(float *re, float *im, const float *tw_re, const float *tw_im);
uint16_t tl_crc16(const uint8_t *data, size_t n);
size_t tl_cobs_encode(const uint8_t *in, size_t n, uint8_t *out, size_t cap);
size_t tl_cobs_decode(const uint8_t *in, size_t n, uint8_t *out, size_t cap);

#endif /* TOWLINE_H */
