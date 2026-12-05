/* Window, paired real FFTs, in-band spectra and conventional beamforming.
 * Definition and normalisation: docs/design/04-signal-processing-design.md section 3. */
#include <math.h>

#include "tl_internal.h"

void tl_beam_init(tl_engine_t *e)
{
    float sum_w2 = 0.0f;
    float sum_a2 = 0.0f;
    const float df = (float)TL_FS_HZ / (float)TL_NFFT;

    for (unsigned i = 0u; i < (unsigned)TL_NFFT; ++i) {
        e->hann[i] = 0.5f - 0.5f * cosf(TL_TWO_PI * (float)i / (float)TL_NFFT);
        sum_w2 += e->hann[i] * e->hann[i];
    }
    for (unsigned k = 0u; k < (unsigned)(TL_NFFT / 2); ++k) {
        const float a = TL_TWO_PI * (float)k / (float)TL_NFFT;
        e->tw_re[k] = cosf(a);
        e->tw_im[k] = -sinf(a);
    }
    for (unsigned n = 0u; n < (unsigned)TL_N_ELEM; ++n) {
        e->shading[n] = 0.54f - 0.46f * cosf(TL_TWO_PI * (float)n / (float)(TL_N_ELEM - 1));
        sum_a2 += e->shading[n] * e->shading[n];
    }
    e->norm = (float)TL_N_BINS * sum_w2 * sum_a2;

    /* Element-step phase at bin k for beam b is k * alpha_b. Store exp(j lo alpha) and exp(j alpha). */
    for (unsigned b = 0u; b < (unsigned)TL_N_BEAMS; ++b) {
        const float theta = (float)b * TL_THETA_STEP_DEG * TL_DEG2RAD;
        const float alpha = TL_TWO_PI * df * TL_SPACING_M * cosf(theta) / TL_SOUND_SPEED_MPS;
        e->beam_lo_re[b] = cosf(alpha * (float)TL_BIN_LO);
        e->beam_lo_im[b] = sinf(alpha * (float)TL_BIN_LO);
        e->beam_dk_re[b] = cosf(alpha);
        e->beam_dk_im[b] = sinf(alpha);
    }
}

static float sample(const tl_engine_t *e, unsigned i, unsigned ch)
{
    const unsigned prev = (unsigned)e->cur ^ 1u;
    const int16_t v = (i < (unsigned)TL_HOP)
        ? e->block[prev][i * (unsigned)TL_N_ELEM + ch]
        : e->block[e->cur][(i - (unsigned)TL_HOP) * (unsigned)TL_N_ELEM + ch];
    return (float)v * (1.0f / 32768.0f);
}

void tl_beam_spectra(tl_engine_t *e)
{
    /* Two real channels per complex FFT: Z = FFT(a + j b),
     * A[k] = (Z[k] + conj Z[N-k]) / 2,  B[k] = (Z[k] - conj Z[N-k]) / (2j). */
    for (unsigned p = 0u; p < (unsigned)(TL_N_ELEM / 2); ++p) {
        const unsigned ca = 2u * p;
        const unsigned cb = ca + 1u;
        for (unsigned i = 0u; i < (unsigned)TL_NFFT; ++i) {
            e->fft_re[i] = sample(e, i, ca) * e->hann[i];
            e->fft_im[i] = sample(e, i, cb) * e->hann[i];
        }
        tl_fft(e->fft_re, e->fft_im, e->tw_re, e->tw_im);
        for (unsigned kk = 0u; kk < (unsigned)TL_N_BINS; ++kk) {
            const unsigned k = (unsigned)TL_BIN_LO + kk;
            const unsigned m = (unsigned)TL_NFFT - k;
            const float zr = e->fft_re[k];
            const float zi = e->fft_im[k];
            const float cr = e->fft_re[m];     /* conj Z[N-k] = (cr, -ci) */
            const float ci = -e->fft_im[m];
            const float dr = zr - cr;
            const float di = zi - ci;
            e->spec_re[ca][kk] = e->shading[ca] * 0.5f * (zr + cr);
            e->spec_im[ca][kk] = e->shading[ca] * 0.5f * (zi + ci);
            e->spec_re[cb][kk] = e->shading[cb] * 0.5f * di;
            e->spec_im[cb][kk] = e->shading[cb] * -0.5f * dr;
        }
    }
}

/* Beams b and N-1-b look at theta and 180 - theta, so their steering phasors are complex
 * conjugates: with x_n p^n = (xr c - xi s) + j(xr s + xi c) and x_n conj(p)^n =
 * (xr c + xi s) + j(xi c - xr s), four real sums give both beams. This shares the phasor
 * recurrence and halves the multiplies; profiling under QEMU showed the beam loop dominates. */
void tl_beam_power_pair(tl_engine_t *e, unsigned beam, float *p_beam, float *p_mirror)
{
    float er = e->beam_lo_re[beam];
    float ei = e->beam_lo_im[beam];
    const float dkr = e->beam_dk_re[beam];
    const float dki = e->beam_dk_im[beam];
    float tot1 = 0.0f;
    float tot2 = 0.0f;

    for (unsigned kk = 0u; kk < (unsigned)TL_N_BINS; ++kk) {
        float c = 1.0f;
        float s = 0.0f;
        float s1 = 0.0f, s2 = 0.0f, s3 = 0.0f, s4 = 0.0f;
        for (unsigned n = 0u; n < (unsigned)TL_N_ELEM; ++n) {
            const float xr = e->spec_re[n][kk];
            const float xi = e->spec_im[n][kk];
            const float t = c * er - s * ei;
            s1 += xr * c;
            s2 += xi * s;
            s3 += xr * s;
            s4 += xi * c;
            s = c * ei + s * er;
            c = t;
        }
        {
            const float b1r = s1 - s2, b1i = s3 + s4;
            const float b2r = s1 + s2, b2i = s4 - s3;
            const float t = er * dkr - ei * dki;
            tot1 += b1r * b1r + b1i * b1i;
            tot2 += b2r * b2r + b2i * b2i;
            ei = er * dki + ei * dkr;
            er = t;
        }
    }
    *p_beam = tot1;
    *p_mirror = tot2;
}

float tl_beam_power(tl_engine_t *e, unsigned beam, float *bin_pow)
{
    float er = e->beam_lo_re[beam];      /* element-step phasor at the current bin */
    float ei = e->beam_lo_im[beam];
    const float dkr = e->beam_dk_re[beam];
    const float dki = e->beam_dk_im[beam];
    float total = 0.0f;

    for (unsigned kk = 0u; kk < (unsigned)TL_N_BINS; ++kk) {
        float pr = 1.0f;
        float pi = 0.0f;
        float acc_r = 0.0f;
        float acc_i = 0.0f;
        for (unsigned n = 0u; n < (unsigned)TL_N_ELEM; ++n) {
            const float xr = e->spec_re[n][kk];
            const float xi = e->spec_im[n][kk];
            float t;
            acc_r += xr * pr - xi * pi;
            acc_i += xr * pi + xi * pr;
            t = pr * er - pi * ei;
            pi = pr * ei + pi * er;
            pr = t;
        }
        {
            const float pw = acc_r * acc_r + acc_i * acc_i;
            const float t = er * dkr - ei * dki;
            if (bin_pow != NULL) {
                bin_pow[kk] = pw;
            }
            total += pw;
            ei = er * dki + ei * dkr;
            er = t;
        }
    }
    return total;
}
