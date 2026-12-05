/* Noise floor, peak picking, parabolic refinement and spectral flatness (docs/design/04 sections 4-5). */
#include <math.h>

#include "tl_internal.h"

#define MAX_CANDIDATES ((TL_N_BEAMS + 1) / 2)

void tl_detect(tl_engine_t *e)
{
    tl_frame_t *o = &e->out;
    float sorted[TL_N_BEAMS];
    uint8_t cand[MAX_CANDIDATES];
    float cand_exc[MAX_CANDIDATES];
    unsigned n_cand = 0u;

    /* Lower-quartile floor: insertion sort of a copy. */
    for (unsigned i = 0u; i < (unsigned)TL_N_BEAMS; ++i) {
        const float v = o->beams_db[i];
        unsigned j = i;
        while (j > 0u && sorted[j - 1u] > v) {
            sorted[j] = sorted[j - 1u];
            --j;
        }
        sorted[j] = v;
    }
    o->floor_db = sorted[TL_FLOOR_RANK];

    /* Local maxima above threshold, kept sorted by excess (descending), ties by beam index. */
    for (unsigned i = 0u; i < (unsigned)TL_N_BEAMS; ++i) {
        const float y = o->beams_db[i];
        const float excess = y - o->floor_db;
        const int left_ok = (i == 0u) || (y > o->beams_db[i - 1u]);
        const int right_ok = (i == (unsigned)TL_N_BEAMS - 1u) || (y > o->beams_db[i + 1u]);
        if (left_ok && right_ok && excess >= TL_DETECT_THRESHOLD_DB && n_cand < (unsigned)MAX_CANDIDATES) {
            unsigned j = n_cand++;
            while (j > 0u && cand_exc[j - 1u] < excess) {
                cand[j] = cand[j - 1u];
                cand_exc[j] = cand_exc[j - 1u];
                --j;
            }
            cand[j] = (uint8_t)i;
            cand_exc[j] = excess;
        }
    }

    o->n_det = 0u;
    for (unsigned c = 0u; c < n_cand && c < (unsigned)TL_MAX_DETECTIONS; ++c) {
        const unsigned i = cand[c];
        tl_detection_t *d = &o->det[o->n_det++];
        float theta = (float)i * TL_THETA_STEP_DEG;
        if (i > 0u && i < (unsigned)TL_N_BEAMS - 1u) {
            const float ym = o->beams_db[i - 1u];
            const float y0 = o->beams_db[i];
            const float yp = o->beams_db[i + 1u];
            const float denom = ym - 2.0f * y0 + yp;
            if (denom < 0.0f) {
                float delta = 0.5f * (ym - yp) / denom;
                if (delta > 0.5f) { delta = 0.5f; }
                if (delta < -0.5f) { delta = -0.5f; }
                theta += delta * TL_THETA_STEP_DEG;
            }
        }
        d->theta_deg = theta;
        d->excess_db = cand_exc[c];
        d->beam = (uint8_t)i;
        {
            float sum = 0.0f;
            float sum_log = 0.0f;
            (void)tl_beam_power(e, i, e->bin_pow);
            for (unsigned k = 0u; k < (unsigned)TL_N_BINS; ++k) {
                const float s = e->bin_pow[k] + TL_EPS;
                sum += s;
                sum_log += logf(s);
            }
            d->flatness = expf(sum_log / (float)TL_N_BINS) / (sum / (float)TL_N_BINS);
        }
    }
}
