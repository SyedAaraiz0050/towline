# 06 — Firmware design

## 1. Target choice

The firmware is written for a **Cortex-M4F at 120 MHz with 256 KB SRAM and 1 MB flash**: the class of a Microchip SAM E54. The [compute estimate](04-signal-processing-design.md#6-computational-cost-per-frame) of about 36 MFLOP/s needs a hardware FPU. A Cortex-M0+ part such as the SAM L21 has no FPU and 40 KB of RAM, so it cannot beamform 16 channels. In a fielded system such a part fits the low-power per-element digitiser and transducer control, which is outside this project.

The emulated board is QEMU's `mps2-an386` (Arm MPS2 with a Cortex-M4 and FPU). Its memories are larger than the real target's, so the **linker script declares the SAM E54 sizes** (1 MB code, 256 KB RAM). A build that would not fit the real part fails to link.

## 2. Layering

```
┌────────────────────────────────────────────────────────────┐
│ app (host/main.c, target/main.c)                           │  loop: read block → process → encode → send
├────────────────────────────────────────────────────────────┤
│ core  (portable C99, no I/O, no registers)                 │
│   tl_engine   block intake, frame scheduling, results      │
│   tl_fft      radix-2 complex FFT, paired real transform   │
│   tl_beam     window, in-band spectra, steering, power     │
│   tl_detect   floor, peaks, interpolation, flatness        │
│   tl_track    Kalman tracker and track management          │
│   tl_proto    CRC-16, COBS, message encoders               │
│   tl_params.h generated from towline/config.py             │
├────────────────────────────────────────────────────────────┤
│ platform (platform.h)                                      │
│   host:   WAV file reader, file writer, clock()            │
│   target: semihosting reader, CMSDK UART, SysTick          │
│   future: ADC+DMA, SERCOM USART + RS-485 driver            │
└────────────────────────────────────────────────────────────┘
```

The core never touches hardware or files, so the same object code runs under the host test harness and on the target.

## 3. Core API

```c
typedef struct tl_engine tl_engine_t;          /* all state, statically allocated by the caller */

tl_status_t tl_init(tl_engine_t *e);
/* Feed one hop: TL_HOP samples × TL_N_ELEM channels, interleaved as a TDM ADC delivers them.
   Returns TL_FRAME_READY once a full 1024-sample window is available (from the 2nd block on). */
tl_status_t tl_push_block(tl_engine_t *e, const int16_t *block);
const tl_frame_t *tl_frame(const tl_engine_t *e);   /* beams, floor, detections, tracks */
size_t tl_encode(const tl_engine_t *e, uint8_t *out, size_t cap);  /* telemetry for this frame */
```

`tl_push_block` takes exactly one DMA half-buffer, so a real ADC driver can call it from a double-buffered DMA completion without another copy.

## 4. Platform interface

```c
size_t   platform_read_block(int16_t *dst, size_t n_values); /* 0 at end of input */
void     platform_serial_write(const uint8_t *buf, size_t n);
uint32_t platform_ticks(void);
void     platform_exit(int code);
```

| Function | Host | QEMU target | Real SAM E54 (not built) |
|---|---|---|---|
| read_block | WAV file | Semihosting `SYS_OPEN`/`SYS_READ` of the same WAV data | DMA from two 8-channel simultaneous-sampling ADCs over SPI |
| serial_write | File | CMSDK UART0 → QEMU `-serial file:` | SERCOM USART with RS-485 driver-enable control |
| ticks | `clock()` | SysTick under `-icount` | DWT cycle counter |
| exit | `exit()` | Semihosting `SYS_EXIT` | Watchdog reset |

## 5. Memory budget (target, static)

| Buffer | Size | Bytes |
|---|---|---|
| Sample window, 16 × 1024 int16 (previous + current hop) | 32 768 | 32 KB |
| In-band spectra, 16 × 154 complex float | 19 712 | 19.3 KB |
| FFT work, 1024 complex float | 8 192 | 8 KB |
| Twiddles, 512 complex float (built at init) | 4 096 | 4 KB |
| Hann window, 1024 float | 4 096 | 4 KB |
| Beam power 91 float, detection beam spectra 4 × 154 float | 2 828 | 2.8 KB |
| Tracker (8 tracks) | ≈ 600 | 0.6 KB |
| Telemetry buffers, 2 × 512 B | 1 024 | 1 KB |
| Input block, 512 × 16 int16 | 16 384 | 16 KB |
| Stack (reserved) | 8 192 | 8 KB |
| **Total** | | **≈ 96 KB of 256 KB** |

Steering phasors are not tabulated: a full table would be 91 × 154 × 16 complex floats = 1.8 MB. Instead each beam computes one `sincosf` for its first bin, then advances bin by bin and element by element with complex multiplications. The phase error after about 200 chained products is near 10⁻⁵ rad, far below what matters.

## 6. Coding rules

- C99, `<stdint.h>` types, `-Wall -Wextra -Wpedantic -Wconversion -Werror` on host and target.
- No `malloc`/`free`, no recursion, no variable-length arrays. Every loop is bounded by a compile-time constant.
- Functions return `tl_status_t`. Out-of-range inputs are rejected, not clamped silently. `TL_ASSERT` aborts on the host and traps to a fault handler on target.
- Internal functions are `static`; the public API is the four functions above.
- Float literals carry the `f` suffix and only `float` maths functions are used (`sinf`, `log10f`), so nothing silently promotes to software double.
- Floating-point contraction is disabled (`-ffp-contract=off`) on both builds, so the host and target compute the same results.

## 7. Build and run

| Target | Toolchain | Command |
|---|---|---|
| Host library, runner, tests | GCC (WinLibs on Windows, gcc on Linux CI) | `make host test` |
| Cortex-M4F image | Arm GNU Toolchain `arm-none-eabi-gcc -mcpu=cortex-m4 -mfpu=fpv4-sp-d16 -mfloat-abi=hard -O2` | `make target` |
| Emulated run | QEMU | `qemu-system-arm -M mps2-an386 -nographic -monitor none -semihosting-config enable=on,target=native -icount shift=0 -serial file:telemetry.bin -kernel towline.elf` |

The startup code sets up the vector table and stack, copies `.data`, zeroes `.bss`, enables the FPU through CPACR, then calls `main`. The build emits a map file, and `arm-none-eabi-size` output (text, data, bss) goes into the README.

## 8. Measured results (QEMU, 2026-12-05)

| Quantity | Value | Budget |
|---|---|---|
| Code (`.text`) | 13.2 KB | 1 MB |
| RAM (`.data` + `.bss` incl. 8 KB stack) | 95.1 KB | 256 KB |
| Emulated instructions per frame, before optimisation | 6.9 M (≈ 108 M/s) | 64 ms per frame |
| After sharing mirror-beam work | **4.6 M (≈ 73 M/s)** | |
| Telemetry, demo scenario | 2.5 kB/s | 11.5 kB/s link |

At one cycle per instruction, 73 M/s is about 61 % of a 120 MHz core. Real Cortex-M4 code averages more than one cycle per instruction (memory wait states, FPU pipeline stalls), so this is a lower bound, not a margin. Next optimisations, in order of expected payoff: CMSIS-DSP `arm_cfft_f32` for the FFTs, `-O3` with loop unrolling of the 16-element inner loop, and an 8° coarse/2° fine beam search if needed.

## 9. Timing method

QEMU is not cycle-accurate. With `-icount shift=0`, QEMU advances virtual time by 1 ns per instruction, so SysTick readings around `tl_push_block` give an **instruction count per frame**. The README reports that figure as instructions under emulation and compares it with the operation estimate. It does not claim real-time margin. Measuring cycles on a SAM E54 with the DWT counter is listed as the first hardware step.
