/* Constant-velocity Kalman tracker in cone angle with M-of-N track management.
 * The order of operations mirrors towline/track.py exactly (docs/design/05 section 1). */
#include <math.h>

#include "tl_internal.h"

#define MAX_PAIRS (TL_MAX_TRACKS * TL_MAX_DETECTIONS)
#define HIT_MASK ((1u << TL_TRK_CONFIRM_WINDOW) - 1u)

typedef struct {
    float d2;
    uint16_t id;
    uint8_t det;
    uint8_t trk;
} pair_t;

static const float R_MEAS = TL_TRK_SIGMA_MEAS_DEG * TL_TRK_SIGMA_MEAS_DEG;

void tl_track_reset(tl_engine_t *e)
{
    e->n_tracks = 0u;
    e->next_id = 1u;
}

static unsigned popcount(uint32_t v)
{
    unsigned c = 0u;
    for (unsigned i = 0u; i < 32u; ++i) {
        c += (unsigned)((v >> i) & 1u);
    }
    return c;
}

static int pair_before(const pair_t *a, const pair_t *b)
{
    if (a->d2 != b->d2) { return a->d2 < b->d2; }
    if (a->id != b->id) { return a->id < b->id; }
    return a->det < b->det;
}

/* A confirmed tonal track rejects clearly broadband detections and vice versa (docs/design/05). */
static int class_ok(const tl_track_t *t, const tl_detection_t *d)
{
    if (!TL_TRK_CLASS_GATE || t->status != (uint8_t)TL_CONFIRMED) {
        return 1;
    }
    if (t->flatness < TL_TRK_TONAL_THRESHOLD && d->flatness > TL_TRK_DET_BROADBAND_MIN) {
        return 0;
    }
    if (t->flatness > TL_TRK_BROADBAND_TRACK_MIN && d->flatness < TL_TRK_DET_TONAL_MAX) {
        return 0;
    }
    return 1;
}

static void predict(tl_track_t *t)
{
    const float dt = TL_DT_S;
    const float q00 = TL_TRK_Q * dt * dt * dt / 3.0f;
    const float q01 = TL_TRK_Q * dt * dt / 2.0f;
    const float q11 = TL_TRK_Q * dt;
    /* A = F P, then P' = A F^T + Q with F = [[1, dt], [0, 1]]. */
    const float a00 = t->P[0][0] + dt * t->P[1][0];
    const float a01 = t->P[0][1] + dt * t->P[1][1];
    const float a10 = t->P[1][0];
    const float a11 = t->P[1][1];
    t->x[0] = t->x[0] + dt * t->x[1];
    t->P[0][0] = a00 + dt * a01 + q00;
    t->P[0][1] = a01 + q01;
    t->P[1][0] = a10 + dt * a11 + q01;
    t->P[1][1] = a11 + q11;
}

static void update(tl_track_t *t, float z)
{
    const float s = t->P[0][0] + R_MEAS;
    const float k0 = t->P[0][0] / s;
    const float k1 = t->P[1][0] / s;
    const float nu = z - t->x[0];
    t->x[0] += k0 * nu;
    t->x[1] += k1 * nu;
    t->P[0][0] -= k0 * k0 * s;
    t->P[0][1] -= k0 * k1 * s;
    t->P[1][0] -= k1 * k0 * s;
    t->P[1][1] -= k1 * k1 * s;
}

void tl_track_step(tl_engine_t *e, uint32_t frame)
{
    const tl_frame_t *o = &e->out;
    pair_t pairs[MAX_PAIRS];
    unsigned n_pairs = 0u;
    int8_t assigned[TL_MAX_TRACKS];
    uint8_t det_used[TL_MAX_DETECTIONS] = {0};
    unsigned keep = 0u;

    /* 1. Predict. */
    for (unsigned i = 0u; i < e->n_tracks; ++i) {
        predict(&e->tracks[i]);
        e->tracks[i].age += 1u;
        e->tracks[i].updated = 0u;
        assigned[i] = -1;
    }

    /* 2. Gate, sort by (d2, id, detection), assign greedily. */
    for (unsigned i = 0u; i < e->n_tracks; ++i) {
        const tl_track_t *t = &e->tracks[i];
        const float s = t->P[0][0] + R_MEAS;
        for (unsigned j = 0u; j < o->n_det; ++j) {
            const float nu = o->det[j].theta_deg - t->x[0];
            const float d2 = nu * nu / s;
            if (d2 <= TL_TRK_GATE_D2 && fabsf(nu) <= TL_TRK_GATE_ABS_DEG && class_ok(t, &o->det[j])) {
                pair_t p;
                unsigned k = n_pairs++;
                p.d2 = d2;
                p.id = t->id;
                p.det = (uint8_t)j;
                p.trk = (uint8_t)i;
                while (k > 0u && pair_before(&p, &pairs[k - 1u])) {
                    pairs[k] = pairs[k - 1u];
                    --k;
                }
                pairs[k] = p;
            }
        }
    }
    for (unsigned k = 0u; k < n_pairs; ++k) {
        if (assigned[pairs[k].trk] < 0 && !det_used[pairs[k].det]) {
            assigned[pairs[k].trk] = (int8_t)pairs[k].det;
            det_used[pairs[k].det] = 1u;
        }
    }

    /* 3. Update. */
    for (unsigned i = 0u; i < e->n_tracks; ++i) {
        tl_track_t *t = &e->tracks[i];
        if (assigned[i] >= 0) {
            const tl_detection_t *d = &o->det[(unsigned)assigned[i]];
            update(t, d->theta_deg);
            t->hits = ((t->hits << 1) | 1u) & HIT_MASK;
            t->misses = 0u;
            t->last_update = frame;
            t->flatness += TL_TRK_FLATNESS_ALPHA * (d->flatness - t->flatness);
            t->updated = 1u;
        } else {
            t->hits = (t->hits << 1) & HIT_MASK;
            t->misses += 1u;
        }
        if (t->x[0] < 0.0f) { t->x[0] = 0.0f; }
        if (t->x[0] > 180.0f) { t->x[0] = 180.0f; }
    }

    /* 4. Confirm and delete, preserving order. */
    for (unsigned i = 0u; i < e->n_tracks; ++i) {
        tl_track_t *t = &e->tracks[i];
        int drop = 0;
        if (t->status == (uint8_t)TL_TENTATIVE) {
            if (popcount(t->hits) >= (unsigned)TL_TRK_CONFIRM_HITS) {
                t->status = (uint8_t)TL_CONFIRMED;
            } else if (t->age >= (uint32_t)TL_TRK_CONFIRM_WINDOW || t->misses >= (uint32_t)TL_TRK_TENTATIVE_MAX_MISSES) {
                drop = 1;
            }
        }
        if (!drop && t->status == (uint8_t)TL_CONFIRMED && frame - t->last_update > (uint32_t)TL_TRK_COAST_FRAMES) {
            drop = 1;
        }
        if (!drop) {
            e->tracks[keep++] = *t;
        }
    }
    e->n_tracks = (uint8_t)keep;

    /* 5. Spawn from unused detections, strongest first. */
    for (unsigned j = 0u; j < o->n_det; ++j) {
        const tl_detection_t *d = &o->det[j];
        int excluded = 0;
        if (det_used[j] || e->n_tracks >= (uint8_t)TL_MAX_TRACKS) {
            continue;
        }
        for (unsigned i = 0u; i < e->n_tracks; ++i) {
            if (fabsf(d->theta_deg - e->tracks[i].x[0]) <= TL_TRK_SPAWN_EXCLUSION_DEG) {
                excluded = 1;
            }
        }
        if (!excluded) {
            tl_track_t *t = &e->tracks[e->n_tracks++];
            t->id = e->next_id++;
            t->status = (uint8_t)TL_TENTATIVE;
            t->updated = 1u;
            t->x[0] = d->theta_deg;
            t->x[1] = 0.0f;
            t->P[0][0] = R_MEAS;
            t->P[0][1] = 0.0f;
            t->P[1][0] = 0.0f;
            t->P[1][1] = TL_TRK_INIT_RATE_SIGMA_DPS * TL_TRK_INIT_RATE_SIGMA_DPS;
            t->hits = 1u;
            t->misses = 0u;
            t->age = 0u;
            t->last_update = frame;
            t->flatness = d->flatness;
        }
    }
}
