#include "psx_fiber.h"

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static psx_fiber_t g_main_fiber;
static volatile int g_phase;

static const uint64_t g_main_vfp[8] = {
    UINT64_C(0x0123456789abcdef), UINT64_C(0x1021324354657687),
    UINT64_C(0x2233445566778899), UINT64_C(0x33445566778899aa),
    UINT64_C(0x445566778899aabb), UINT64_C(0x5566778899aabbcc),
    UINT64_C(0x66778899aabbccdd), UINT64_C(0x778899aabbccddee)
};
static const uint64_t g_fiber_vfp[8] = {
    UINT64_C(0xfedcba9876543210), UINT64_C(0x8877665544332211),
    UINT64_C(0x99aabbccddeeff00), UINT64_C(0xaabbccddeeff0011),
    UINT64_C(0xbbccddeeff001122), UINT64_C(0xccddeeff00112233),
    UINT64_C(0xddeeff0011223344), UINT64_C(0xeeff001122334455)
};

static void set_vfp(const uint64_t *values) {
    __asm__ volatile("vldmia %0, {d8-d15}" : : "r"(values) : "memory");
}

static void get_vfp(uint64_t *values) {
    __asm__ volatile("vstmia %0, {d8-d15}" : : "r"(values) : "memory");
}

static void set_fpscr(uint32_t value) {
    __asm__ volatile("vmsr fpscr, %0" : : "r"(value));
}

static uint32_t get_fpscr(void) {
    uint32_t value;
    __asm__ volatile("vmrs %0, fpscr" : "=r"(value));
    return value;
}

static void check_vfp(const uint64_t *expected, const char *who) {
    uint64_t actual[8];
    get_vfp(actual);
    if (memcmp(actual, expected, sizeof(actual)) != 0) {
        fprintf(stderr, "%s: VFP d8-d15 state was not preserved\n", who);
        abort();
    }
}

static void check_fpscr(uint32_t expected, const char *who) {
    uint32_t actual = get_fpscr();
    if ((actual & 0x00c00000u) != (expected & 0x00c00000u)) {
        fprintf(stderr, "%s: FPSCR rounding mode was not preserved: 0x%08x\n",
                who, actual);
        abort();
    }
}

static void fiber_entry(void *arg) {
    (void)arg;
    psx_fiber_t self = psx_fiber_current();
    volatile uint32_t stack_probe = 0;
    if (!self || self == g_main_fiber || ((uintptr_t)&stack_probe & 7u) != 0) {
        fprintf(stderr, "fiber handle or AAPCS stack alignment failed\n");
        abort();
    }

    const uint32_t fiber_fpscr = (get_fpscr() & ~0x00c00000u) | 0x00800000u;
    set_fpscr(fiber_fpscr);
    set_vfp(g_fiber_vfp);
    g_phase = 1;
    psx_fiber_switch(g_main_fiber);

    if (g_phase != 2) abort();
    check_vfp(g_fiber_vfp, "fiber after resume");
    check_fpscr(fiber_fpscr, "fiber after resume");

    g_phase = 3;
    psx_fiber_switch(g_main_fiber);
    abort();
}

int main(void) {
    const uint32_t original_fpscr = get_fpscr();
    const uint32_t main_fpscr = (original_fpscr & ~0x00c00000u) | 0x00400000u;

    g_main_fiber = psx_fiber_convert_thread();
    if (!g_main_fiber || psx_fiber_convert_thread() != g_main_fiber) {
        fprintf(stderr, "thread-to-fiber conversion is not idempotent\n");
        return 1;
    }

    psx_fiber_t fiber = psx_fiber_create(65536, fiber_entry, NULL);
    if (!fiber) {
        fprintf(stderr, "fiber allocation failed\n");
        return 1;
    }

    set_fpscr(main_fpscr);
    set_vfp(g_main_vfp);
    psx_fiber_switch(fiber);
    if (g_phase != 1 || psx_fiber_current() != g_main_fiber) abort();
    check_vfp(g_main_vfp, "main after first yield");
    check_fpscr(main_fpscr, "main after first yield");

    g_phase = 2;
    psx_fiber_switch(fiber);
    if (g_phase != 3 || psx_fiber_current() != g_main_fiber) abort();
    check_vfp(g_main_vfp, "main after second yield");
    check_fpscr(main_fpscr, "main after second yield");

    psx_fiber_destroy(fiber);
    set_fpscr(original_fpscr);
    puts("ARMv7 fiber context-switch smoke: PASS");
    return 0;
}
