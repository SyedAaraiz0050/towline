/* Target application: read 16-channel blocks, run the core, stream telemetry on the UART.
 * Input is a 16-channel 8 kHz 16-bit WAV named input.wav in QEMU's working directory. */
#include <string.h>

#include "platform.h"
#include "towline.h"

static tl_engine_t engine;
static int16_t block[TL_HOP * TL_N_ELEM];
static uint8_t telemetry[TL_TELEMETRY_MAX];

static void log_u32(const char *label, uint32_t v)
{
    char buf[48];
    char digits[11];
    size_t n = 0u;
    size_t w = 0u;
    do { digits[n++] = (char)('0' + (v % 10u)); v /= 10u; } while (v != 0u && n < sizeof(digits));
    while (label[w] != '\0' && w < 32u) { buf[w] = label[w]; ++w; }
    while (n > 0u) { buf[w++] = digits[--n]; }
    buf[w++] = '\n';
    buf[w] = '\0';
    platform_log(buf);
}

/* Skip the RIFF header up to the start of the data chunk. Returns 0 on success. */
static int skip_wav_header(void)
{
    int16_t hdr[6];
    if (platform_read_block(hdr, 6u) != 6u || memcmp(hdr, "RIFF", 4) != 0 || memcmp((const uint8_t *)hdr + 8, "WAVE", 4) != 0) {
        return -1;
    }
    for (unsigned guard = 0u; guard < 16u; ++guard) {
        int16_t ck[4];
        uint32_t size;
        if (platform_read_block(ck, 4u) != 4u) { return -1; }
        size = (uint32_t)(uint16_t)ck[2] | ((uint32_t)(uint16_t)ck[3] << 16);
        if (memcmp(ck, "data", 4) == 0) { return 0; }
        size += size & 1u;
        while (size >= 2u) {                       /* chunk sizes in WAV files here are even */
            int16_t junk;
            if (platform_read_block(&junk, 1u) != 1u) { return -1; }
            size -= 2u;
        }
    }
    return -1;
}

int main(void)
{
    platform_serial_init();
    platform_ticks_init();
    if (platform_open_input("input.wav") != 0 || skip_wav_header() != 0) {
        platform_log("cannot open input.wav\n");
        return 1;
    }
    tl_init(&engine);
    for (;;) {
        uint32_t t0, t1, insn;
        tl_status_t st;
        if (platform_read_block(block, (size_t)(TL_HOP * TL_N_ELEM)) != (size_t)(TL_HOP * TL_N_ELEM)) {
            break;
        }
        t0 = platform_ticks();
        st = tl_push_block(&engine, block);
        t1 = platform_ticks();
        if (st == TL_FRAME_READY) {
            insn = platform_ticks_to_insn((t0 - t1) & 0x00FFFFFFu);   /* SysTick counts down */
            engine.stats.insn_last = insn;
            if (insn > engine.stats.insn_max) { engine.stats.insn_max = insn; }
            platform_serial_write(telemetry, tl_encode(&engine, telemetry, sizeof(telemetry)));
        }
    }
    log_u32("frames ", engine.stats.frames);
    log_u32("insn_per_frame_last ", engine.stats.insn_last);
    log_u32("insn_per_frame_max ", engine.stats.insn_max);
    return 0;
}
