/* Internal interfaces between core modules. Not part of the public API. */
#ifndef TL_INTERNAL_H
#define TL_INTERNAL_H

#include "towline.h"

#define TL_TWO_PI 6.28318530717958647692f
#define TL_DEG2RAD 0.01745329251994329577f
#define TL_EPS 1e-30f

void tl_beam_init(tl_engine_t *e);
void tl_beam_spectra(tl_engine_t *e);
/* Total in-band power of one beam; per-bin powers written to bin_pow when it is not NULL. */
float tl_beam_power(tl_engine_t *e, unsigned beam, float *bin_pow);
/* Powers of beam b and its mirror N-1-b (180 - theta) in one pass. */
void tl_beam_power_pair(tl_engine_t *e, unsigned beam, float *p_beam, float *p_mirror);

void tl_detect(tl_engine_t *e);

void tl_track_reset(tl_engine_t *e);
void tl_track_step(tl_engine_t *e, uint32_t frame);

#endif /* TL_INTERNAL_H */
