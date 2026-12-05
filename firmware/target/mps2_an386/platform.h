/* Platform layer (docs/design/06 section 4). Everything hardware- or host-specific is behind
 * these calls; the core never touches registers or files. */
#ifndef PLATFORM_H
#define PLATFORM_H

#include <stddef.h>
#include <stdint.h>

/* Open the sample source. Returns 0 on success. */
int platform_open_input(const char *name);
/* Read up to n int16 values; returns the number read (0 at end of input). */
size_t platform_read_block(int16_t *dst, size_t n_values);
void platform_serial_init(void);
void platform_serial_write(const uint8_t *buf, size_t n);
void platform_ticks_init(void);
uint32_t platform_ticks(void);               /* free-running, counts down, 24 bits */
uint32_t platform_ticks_to_insn(uint32_t ticks);
void platform_log(const char *s);
void platform_exit(int code) __attribute__((noreturn));

#endif /* PLATFORM_H */
