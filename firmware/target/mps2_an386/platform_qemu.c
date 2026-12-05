/* Platform layer for QEMU mps2-an386:
 *   input  : ARM semihosting file reads (stands in for ADC + DMA)
 *   serial : CMSDK APB UART0 at 0x40004000 (stands in for SERCOM USART + RS-485)
 *   time   : SysTick on the 25 MHz core clock; under `-icount shift=0` QEMU advances
 *            1 ns per instruction, so 1 tick = 40 emulated instructions. */
#include "platform.h"

/* ---- semihosting ---- */
#define SYS_OPEN   0x01u
#define SYS_WRITE0 0x04u
#define SYS_READ   0x06u
#define SYS_EXIT   0x18u
#define ADP_APPLICATION_EXIT 0x20026u
#define ADP_RUNTIME_ERROR    0x20023u

static int semihost(uint32_t op, const void *arg)
{
    register uint32_t r0 __asm("r0") = op;
    register const void *r1 __asm("r1") = arg;
    __asm volatile ("bkpt 0xAB" : "+r"(r0) : "r"(r1) : "memory");
    return (int)r0;
}

static int input_handle = -1;

int platform_open_input(const char *name)
{
    uint32_t len = 0u;
    uint32_t args[3];
    while (name[len] != '\0') { ++len; }
    args[0] = (uint32_t)name;
    args[1] = 1u;              /* "rb" */
    args[2] = len;
    input_handle = semihost(SYS_OPEN, args);
    return input_handle < 0 ? -1 : 0;
}

size_t platform_read_block(int16_t *dst, size_t n_values)
{
    uint32_t args[3];
    int not_read;
    if (input_handle < 0) { return 0u; }
    args[0] = (uint32_t)input_handle;
    args[1] = (uint32_t)dst;
    args[2] = (uint32_t)(n_values * sizeof(int16_t));
    not_read = semihost(SYS_READ, args);         /* returns the number of bytes NOT read */
    return (args[2] - (uint32_t)not_read) / sizeof(int16_t);
}

void platform_log(const char *s)
{
    (void)semihost(SYS_WRITE0, s);
}

void platform_exit(int code)
{
    (void)semihost(SYS_EXIT, (const void *)(code == 0 ? ADP_APPLICATION_EXIT : ADP_RUNTIME_ERROR));
    for (;;) { }
}

/* ---- CMSDK APB UART0 ---- */
#define UART0_BASE 0x40004000u
#define UART_DATA    (*(volatile uint32_t *)(UART0_BASE + 0x00u))
#define UART_STATE   (*(volatile uint32_t *)(UART0_BASE + 0x04u))
#define UART_CTRL    (*(volatile uint32_t *)(UART0_BASE + 0x08u))
#define UART_BAUDDIV (*(volatile uint32_t *)(UART0_BASE + 0x10u))
#define UART_TX_FULL 0x1u
#define UART_TX_EN   0x1u

void platform_serial_init(void)
{
    UART_BAUDDIV = 217u;       /* 25 MHz / 115200 */
    UART_CTRL = UART_TX_EN;
}

void platform_serial_write(const uint8_t *buf, size_t n)
{
    for (size_t i = 0u; i < n; ++i) {
        while (UART_STATE & UART_TX_FULL) { }
        UART_DATA = buf[i];
    }
}

/* ---- SysTick ---- */
#define SYST_CSR (*(volatile uint32_t *)0xE000E010u)
#define SYST_RVR (*(volatile uint32_t *)0xE000E014u)
#define SYST_CVR (*(volatile uint32_t *)0xE000E018u)
#define CORE_CLOCK_HZ 25000000u

void platform_ticks_init(void)
{
    SYST_RVR = 0x00FFFFFFu;
    SYST_CVR = 0u;
    SYST_CSR = 0x5u;           /* enable, processor clock, no interrupt */
}

uint32_t platform_ticks(void)
{
    return SYST_CVR & 0x00FFFFFFu;
}

uint32_t platform_ticks_to_insn(uint32_t ticks)
{
    return ticks * (1000000000u / CORE_CLOCK_HZ);
}
