/* In-place iterative radix-2 decimation-in-time FFT of length TL_NFFT.
 * Twiddles tw[k] = exp(-j 2 pi k / N), k < N/2, are built by tl_init.
 * Bit reversal is computed on the fly to avoid a 2 KB index table. */
#include "tl_internal.h"

static uint32_t bit_reverse(uint32_t x)
{
    uint32_t r = 0u;
    for (unsigned i = 0u; i < (unsigned)TL_LOG2_NFFT; ++i) {
        r = (r << 1) | (x & 1u);
        x >>= 1;
    }
    return r;
}

void tl_fft(float *re, float *im, const float *tw_re, const float *tw_im)
{
    for (uint32_t i = 0u; i < (uint32_t)TL_NFFT; ++i) {
        const uint32_t j = bit_reverse(i);
        if (j > i) {
            float t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t;
        }
    }
    for (uint32_t len = 2u; len <= (uint32_t)TL_NFFT; len <<= 1) {
        const uint32_t half = len >> 1;
        const uint32_t step = (uint32_t)TL_NFFT / len;
        for (uint32_t i = 0u; i < (uint32_t)TL_NFFT; i += len) {
            for (uint32_t k = 0u; k < half; ++k) {
                const float wr = tw_re[k * step];
                const float wi = tw_im[k * step];
                const uint32_t a = i + k;
                const uint32_t b = a + half;
                const float tr = re[b] * wr - im[b] * wi;
                const float ti = re[b] * wi + im[b] * wr;
                re[b] = re[a] - tr;
                im[b] = im[a] - ti;
                re[a] += tr;
                im[a] += ti;
            }
        }
    }
}
