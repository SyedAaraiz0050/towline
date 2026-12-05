/* Host runner: process a 16-channel WAV with the C core and write the outputs that the
 * golden-vector check compares against the Python reference.
 *
 *   towline_host <input.wav> <outdir>
 *
 * Writes outdir/beams.f32, floor.f32, detections.csv, tracks.csv, telemetry.bin, timing.txt.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "towline.h"

static tl_engine_t engine;           /* ~100 KB: static, as on the target */
static int16_t block[TL_HOP * TL_N_ELEM];
static uint8_t telemetry[TL_TELEMETRY_MAX];

static uint32_t rd_u32(const uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24); }
static uint16_t rd_u16(const uint8_t *p) { return (uint16_t)((uint32_t)p[0] | ((uint32_t)p[1] << 8)); }

/* Position f at the start of the data chunk; returns its size in bytes or 0 on error. */
static uint32_t open_wav(FILE *f)
{
    uint8_t hdr[12];
    uint8_t ck[8];
    int fmt_ok = 0;
    if (fread(hdr, 1, 12, f) != 12 || memcmp(hdr, "RIFF", 4) != 0 || memcmp(hdr + 8, "WAVE", 4) != 0) {
        return 0;
    }
    while (fread(ck, 1, 8, f) == 8) {
        const uint32_t size = rd_u32(ck + 4);
        if (memcmp(ck, "fmt ", 4) == 0) {
            uint8_t fmt[40];
            const size_t n = size < sizeof(fmt) ? size : sizeof(fmt);
            if (fread(fmt, 1, n, f) != n) { return 0; }
            if (size > n && fseek(f, (long)(size - n), SEEK_CUR) != 0) { return 0; }
            fmt_ok = rd_u16(fmt + 2) == TL_N_ELEM && rd_u32(fmt + 4) == (uint32_t)TL_FS_HZ && rd_u16(fmt + 14) == 16u;
            if (!fmt_ok) {
                fprintf(stderr, "WAV must be %d channels, %d Hz, 16-bit\n", TL_N_ELEM, TL_FS_HZ);
                return 0;
            }
        } else if (memcmp(ck, "data", 4) == 0) {
            return fmt_ok ? size : 0u;
        } else if (fseek(f, (long)(size + (size & 1u)), SEEK_CUR) != 0) {
            return 0;
        }
    }
    return 0;
}

static FILE *open_out(const char *dir, const char *name, const char *mode)
{
    char path[4096];
    FILE *f;
    snprintf(path, sizeof(path), "%s/%s", dir, name);
    f = fopen(path, mode);
    if (f == NULL) {
        fprintf(stderr, "cannot open %s\n", path);
        exit(2);
    }
    return f;
}

int main(int argc, char **argv)
{
    FILE *in, *f_beams, *f_floor, *f_det, *f_trk, *f_tel, *f_time;
    uint32_t data_bytes, blocks;
    clock_t t0, t1;

    if (argc != 3) {
        fprintf(stderr, "usage: %s <input.wav> <outdir>\n", argv[0]);
        return 1;
    }
    in = fopen(argv[1], "rb");
    if (in == NULL || (data_bytes = open_wav(in)) == 0u) {
        fprintf(stderr, "cannot read %s\n", argv[1]);
        return 1;
    }
    blocks = data_bytes / (uint32_t)sizeof(block);

    f_beams = open_out(argv[2], "beams.f32", "wb");
    f_floor = open_out(argv[2], "floor.f32", "wb");
    f_det = open_out(argv[2], "detections.csv", "w");
    f_trk = open_out(argv[2], "tracks.csv", "w");
    f_tel = open_out(argv[2], "telemetry.bin", "wb");
    fprintf(f_det, "frame,theta_deg,excess_db,flatness,beam\n");
    fprintf(f_trk, "frame,id,status,theta_deg,rate_dps,sigma_deg,flatness,tonal,age,hits,updated\n");

    tl_init(&engine);
    t0 = clock();
    for (uint32_t b = 0u; b < blocks; ++b) {
        if (fread(block, sizeof(block), 1, in) != 1) {
            break;
        }
        if (tl_push_block(&engine, block) == TL_FRAME_READY) {
            const tl_frame_t *o = tl_frame(&engine);
            const size_t n = tl_encode(&engine, telemetry, sizeof(telemetry));
            fwrite(o->beams_db, sizeof(float), TL_N_BEAMS, f_beams);
            fwrite(&o->floor_db, sizeof(float), 1, f_floor);
            fwrite(telemetry, 1, n, f_tel);
            for (unsigned j = 0u; j < o->n_det; ++j) {
                fprintf(f_det, "%lu,%.6f,%.6f,%.6f,%u\n", (unsigned long)o->frame, (double)o->det[j].theta_deg,
                        (double)o->det[j].excess_db, (double)o->det[j].flatness, (unsigned)o->det[j].beam);
            }
            for (unsigned i = 0u; i < o->n_tracks; ++i) {
                const tl_track_t *t = &o->tracks[i];
                fprintf(f_trk, "%lu,%u,%u,%.6f,%.6f,%.6f,%.6f,%d,%lu,%lu,%u\n", (unsigned long)o->frame,
                        (unsigned)t->id, (unsigned)t->status, (double)t->x[0], (double)t->x[1],
                        (double)sqrtf(t->P[0][0]), (double)t->flatness, t->flatness < TL_TRK_TONAL_THRESHOLD,
                        (unsigned long)t->age, (unsigned long)t->hits, (unsigned)t->updated);
            }
        }
    }
    t1 = clock();

    f_time = open_out(argv[2], "timing.txt", "w");
    fprintf(f_time, "frames %lu\nseconds %.3f\nms_per_frame %.4f\n", (unsigned long)engine.stats.frames,
            (double)(t1 - t0) / CLOCKS_PER_SEC,
            engine.stats.frames ? 1000.0 * (double)(t1 - t0) / CLOCKS_PER_SEC / (double)engine.stats.frames : 0.0);
    fclose(f_time);
    fclose(in); fclose(f_beams); fclose(f_floor); fclose(f_det); fclose(f_trk); fclose(f_tel);
    printf("%lu frames, %.2f ms/frame on host\n", (unsigned long)engine.stats.frames,
           engine.stats.frames ? 1000.0 * (double)(t1 - t0) / CLOCKS_PER_SEC / (double)engine.stats.frames : 0.0);
    return 0;
}
