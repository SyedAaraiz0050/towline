/* C unit tests for core primitives (docs/design/08 section 1, C unit layer). */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "towline.h"

static int failures = 0;

#define CHECK(cond, msg) do { if (!(cond)) { printf("FAIL: %s\n", msg); ++failures; } else { printf("ok:   %s\n", msg); } } while (0)

static uint32_t lcg_state = 12345u;
static float lcg(void)
{
    lcg_state = lcg_state * 1664525u + 1013904223u;
    return (float)(lcg_state >> 8) / 16777216.0f - 0.5f;
}

static tl_engine_t eng;
static float re[TL_NFFT], im[TL_NFFT];
static double ref_re[TL_NFFT], ref_im[TL_NFFT];

static void test_fft(void)
{
    double max_err = 0.0, max_mag = 0.0;
    tl_init(&eng);
    for (unsigned i = 0u; i < (unsigned)TL_NFFT; ++i) { re[i] = lcg(); im[i] = lcg(); }
    for (unsigned k = 0u; k < (unsigned)TL_NFFT; ++k) {
        double sr = 0.0, si = 0.0;
        for (unsigned n = 0u; n < (unsigned)TL_NFFT; ++n) {
            const double a = -6.283185307179586 * (double)((k * n) % (unsigned)TL_NFFT) / (double)TL_NFFT;
            sr += (double)re[n] * cos(a) - (double)im[n] * sin(a);
            si += (double)re[n] * sin(a) + (double)im[n] * cos(a);
        }
        ref_re[k] = sr; ref_im[k] = si;
    }
    tl_fft(re, im, eng.tw_re, eng.tw_im);
    for (unsigned k = 0u; k < (unsigned)TL_NFFT; ++k) {
        const double er = fabs((double)re[k] - ref_re[k]), ei = fabs((double)im[k] - ref_im[k]);
        const double m = sqrt(ref_re[k] * ref_re[k] + ref_im[k] * ref_im[k]);
        if (er > max_err) { max_err = er; }
        if (ei > max_err) { max_err = ei; }
        if (m > max_mag) { max_mag = m; }
    }
    printf("      FFT max abs error %.3g (max |X| %.3g)\n", max_err, max_mag);
    CHECK(max_err < 1e-5 * max_mag, "FFT matches direct DFT within 1e-5 of peak magnitude");
}

static void test_crc(void)
{
    const uint8_t msg[] = "123456789";
    CHECK(tl_crc16(msg, 9u) == 0x29B1u, "CRC-16/CCITT-FALSE check value 0x29B1");
}

static void test_cobs(void)
{
    const uint8_t a[] = {0x00};
    const uint8_t a_enc[] = {0x01, 0x01};
    const uint8_t b[] = {0x11, 0x22, 0x00, 0x33};
    const uint8_t b_enc[] = {0x03, 0x11, 0x22, 0x02, 0x33};
    uint8_t enc[600], dec[600], src[520];
    size_t n;
    int roundtrip_ok = 1;

    n = tl_cobs_encode(a, sizeof(a), enc, sizeof(enc));
    CHECK(n == sizeof(a_enc) && memcmp(enc, a_enc, n) == 0, "COBS encodes {00}");
    n = tl_cobs_encode(b, sizeof(b), enc, sizeof(enc));
    CHECK(n == sizeof(b_enc) && memcmp(enc, b_enc, n) == 0, "COBS encodes {11 22 00 33}");

    for (unsigned trial = 0u; trial < 200u; ++trial) {
        const size_t len = (size_t)(trial * 7u % 515u) + 1u;
        for (size_t i = 0u; i < len; ++i) {
            src[i] = (lcg() > 0.3f) ? 0u : (uint8_t)(1u + (lcg_state >> 24) % 255u);
        }
        n = tl_cobs_encode(src, len, enc, sizeof(enc));
        if (n == 0u || memchr(enc, 0, n) != NULL) { roundtrip_ok = 0; break; }
        if (tl_cobs_decode(enc, n, dec, sizeof(dec)) != len || memcmp(src, dec, len) != 0) { roundtrip_ok = 0; break; }
    }
    CHECK(roundtrip_ok, "COBS round trip, 200 random frames up to 515 bytes, no zeros in output");
}

static void test_engine_framing(void)
{
    static int16_t blk[TL_HOP * TL_N_ELEM];
    tl_init(&eng);
    memset(blk, 0, sizeof(blk));
    CHECK(tl_push_block(&eng, blk) == TL_OK, "first block buffers only");
    CHECK(tl_push_block(&eng, blk) == TL_FRAME_READY && tl_frame(&eng)->frame == 0u, "second block yields frame 0");
    CHECK(tl_push_block(&eng, blk) == TL_FRAME_READY && tl_frame(&eng)->frame == 1u, "third block yields frame 1");
    CHECK(tl_push_block(NULL, blk) == TL_ERR_ARG, "NULL engine rejected");
}

int main(void)
{
    test_fft();
    test_crc();
    test_cobs();
    test_engine_framing();
    printf("%s (%d failure%s)\n", failures ? "FAILED" : "PASSED", failures, failures == 1 ? "" : "s");
    return failures ? 1 : 0;
}
