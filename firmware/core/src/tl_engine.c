/* Block intake and per-frame scheduling. */
#include <math.h>
#include <string.h>

#include "tl_internal.h"

tl_status_t tl_init(tl_engine_t *e)
{
    if (e == NULL) {
        return TL_ERR_ARG;
    }
    memset(e, 0, sizeof(*e));
    tl_beam_init(e);
    tl_track_reset(e);
    return TL_OK;
}

tl_status_t tl_push_block(tl_engine_t *e, const int16_t *block)
{
    if (e == NULL || block == NULL) {
        return TL_ERR_ARG;
    }
    e->cur ^= 1u;
    memcpy(e->block[e->cur], block, sizeof(e->block[0]));
    for (unsigned i = 0u; i < (unsigned)(TL_HOP * TL_N_ELEM); ++i) {
        if (block[i] == INT16_MAX || block[i] == INT16_MIN) {
            e->stats.clipped += 1u;
        }
    }
    e->blocks_seen += 1u;
    if (e->blocks_seen < 2u) {
        return TL_OK;
    }

    e->out.frame = e->blocks_seen - 2u;
    tl_beam_spectra(e);
    for (unsigned b = 0u; b < (unsigned)TL_N_BEAMS / 2u; ++b) {
        const unsigned m = (unsigned)TL_N_BEAMS - 1u - b;
        float p1, p2;
        tl_beam_power_pair(e, b, &p1, &p2);
        e->out.beams_db[b] = 10.0f * log10f(p1 / e->norm + TL_EPS);
        e->out.beams_db[m] = 10.0f * log10f(p2 / e->norm + TL_EPS);
    }
    if ((unsigned)TL_N_BEAMS % 2u == 1u) {   /* broadside beam has no mirror */
        const unsigned mid = (unsigned)TL_N_BEAMS / 2u;
        e->out.beams_db[mid] = 10.0f * log10f(tl_beam_power(e, mid, NULL) / e->norm + TL_EPS);
    }
    tl_detect(e);
    tl_track_step(e, e->out.frame);
    e->out.n_tracks = e->n_tracks;
    memcpy(e->out.tracks, e->tracks, sizeof(e->tracks[0]) * e->n_tracks);
    e->stats.frames += 1u;
    return TL_FRAME_READY;
}

const tl_frame_t *tl_frame(const tl_engine_t *e)
{
    return &e->out;
}
