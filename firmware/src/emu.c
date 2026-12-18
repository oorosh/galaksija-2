#include "emu.h"

#include <string.h>

#include "z80.h"
#include "roms.h"
#include "romc.h"
#include "ay.h"

#define CPU_HZ 3072000u
#define FRAME_HZ 50u
#define FRAME_CYCLES (CPU_HZ / FRAME_HZ)   // 61440 T-states

#define IO_CTRL_PORT 0x80u
#define ROMC_CTRL_PORT 0x82u
#define ATTR_BASE    0xE000u
#define ATTR2_BASE   0xE200u
#define ATTR3_BASE   0xE400u

volatile uint8_t gal_keys[GAL_KEY_COUNT];

static uint8_t ram[0x4000];               // 0x2800..0x67FF (16 KB)
static uint8_t attrs[GAL_ATTR_COUNT];     // 0xE000..0xE1FF (bg + top fg)
static uint8_t attrs2[GAL_ATTR_COUNT];    // 0xE200..0xE3FF (mid/bottom fg)
static uint8_t attrs3[GAL_ATTR_COUNT];    // 0xE400..0xE5FF (right-half fg)
static uint8_t color_mode;                // port 0x80 latch bits 0-2
static uint8_t romc_overlay;              // port 0x82 bit 0: ROM C at 0x0000
static bool color_demo_active;
static bool video_dirty;
static z80 cpu;
static uint32_t target_cycles;

static uint8_t gal_read(void *user, uint16_t addr) {
    (void)user;
    if (addr < 0x1000) {
        // Boot overlay: ROM C first 4 KB replaces ROM A while port 0x82 bit 0 = 1.
        if (romc_overlay) return GAL_ROM_C[addr];
        return GAL_ROM_A[addr];
    }
    if (addr < 0x2000) return GAL_ROM_B[addr - 0x1000];
    if (addr < 0x2800) {
        int k = (int)addr - 0x2000;
        if (k >= 0 && k < GAL_KEY_COUNT) return gal_keys[k] ? 0xFE : 0xFF;
        return 0xFF;
    }
    if (addr < 0x6800) return ram[addr - 0x2800];
    if (addr >= 0x8000 && addr < 0xA000) return GAL_ROM_C[addr - 0x8000];
    if (addr >= ATTR_BASE && addr < ATTR_BASE + GAL_ATTR_COUNT) {
        return attrs[addr - ATTR_BASE];
    }
    if (addr >= ATTR2_BASE && addr < ATTR2_BASE + GAL_ATTR_COUNT) {
        return attrs2[addr - ATTR2_BASE];
    }
    if (addr >= ATTR3_BASE && addr < ATTR3_BASE + GAL_ATTR_COUNT) {
        return attrs3[addr - ATTR3_BASE];
    }
    return 0xFF;
}

static void gal_write(void *user, uint16_t addr, uint8_t value) {
    (void)user;
    if (addr >= 0x2800 && addr < 0x6800) {
        uint16_t off = (uint16_t)(addr - 0x2800);
        if (off < 512 && ram[off] != value) video_dirty = true;
        ram[off] = value;
    } else if (addr >= ATTR_BASE && addr < ATTR_BASE + GAL_ATTR_COUNT) {
        uint16_t off = (uint16_t)(addr - ATTR_BASE);
        if (attrs[off] != value) video_dirty = true;
        attrs[off] = value;
    } else if (addr >= ATTR2_BASE && addr < ATTR2_BASE + GAL_ATTR_COUNT) {
        uint16_t off = (uint16_t)(addr - ATTR2_BASE);
        if (attrs2[off] != value) video_dirty = true;
        attrs2[off] = value;
    } else if (addr >= ATTR3_BASE && addr < ATTR3_BASE + GAL_ATTR_COUNT) {
        uint16_t off = (uint16_t)(addr - ATTR3_BASE);
        if (attrs3[off] != value) video_dirty = true;
        attrs3[off] = value;
    }
}

static uint8_t gal_port_in(z80 *z, uint8_t port) {
    (void)z;
    if (port == IO_CTRL_PORT) return color_mode;
    if (port == ROMC_CTRL_PORT) return romc_overlay;
    // AY/YM2149 is write-only on the Galaksija sound interface.
    return 0xFF;
}

static void gal_port_out(z80 *z, uint8_t port, uint8_t value) {
    (void)z;
    if (port == IO_CTRL_PORT) {
        uint8_t next = value & 7;
        if (next != color_mode) video_dirty = true;
        color_mode = next;
    } else if (port == ROMC_CTRL_PORT) {
        romc_overlay = value & 1;
    } else if (port == 0x00 || port == 0xBE) {
        ay_select(value);
    } else if (port == 0x01 || port == 0xBF) {
        ay_write(value);
    }
}

void gal_reset(void) {
    memset(ram, 0, sizeof(ram));
    memset((void *)gal_keys, 0, sizeof(gal_keys));
    for (int i = 0; i < 512; i++) ram[i] = ' ';   // video RAM 0x2800..0x29FF
    memset(attrs, 0x0F, sizeof(attrs));           // paper white on void
    memset(attrs2, 0xFF, sizeof(attrs2));         // default bands = white fg
    memset(attrs3, 0x0F, sizeof(attrs3));         // default right-half fg = 15
    // Galaksija 2.0 look by default: colour palette enabled, attributes all
    // default, 3-band and right-half override modes off (bits 1-2 = 0). Old
    // Galaksija 1 software never touches attrs/port 0x80, so it runs unchanged.
    color_mode = 1;
    romc_overlay = 1;   // boot: ROM C first 4 KB responds at 0x0000
    color_demo_active = false;
    video_dirty = true;
    ay_reset();

    z80_init(&cpu);
    cpu.read_byte = gal_read;
    cpu.write_byte = gal_write;
    cpu.port_in = gal_port_in;
    cpu.port_out = gal_port_out;
    target_cycles = 0;
}

void gal_run_frame(void) {
    target_cycles += FRAME_CYCLES;
    z80_gen_int(&cpu, 0xFF);
    // Signed difference handles the 32-bit cycle counter wrapping (~23 min).
    while ((int32_t)((uint32_t)cpu.cyc - target_cycles) < 0) z80_step(&cpu);
}

const uint8_t *gal_screen(void) {
    return ram;   // video RAM starts at 0x2800 = ram[0]
}

const uint8_t *gal_attrs(void) {
    return attrs;
}

const uint8_t *gal_attrs2(void) {
    return attrs2;
}

const uint8_t *gal_attrs3(void) {
    return attrs3;
}

int gal_color_mode(void) {
    return color_mode;
}

bool gal_video_dirty(void) {
    return video_dirty;
}

void gal_clear_video_dirty(void) {
    video_dirty = false;
}

void gal_mem_write(uint16_t addr, uint8_t value) {
    gal_write(NULL, addr, value);
}

void gal_warm_start(void) {
    cpu.pc = 0x0317;   // Galaksija BASIC warm start entry point
}

void gal_color_demo_toggle(void) {
    if (!color_demo_active) {
        color_demo_active = true;
        color_mode = 1;
        for (int y = 0; y < 16; y++) {
            for (int x = 0; x < 32; x++) {
                // 16 vertical colour bars, two character columns wide.
                uint8_t bg = (uint8_t)((x / 2) & 15);
                uint8_t fg = (bg >= 9 || bg == 7 || bg == 6) ? 0 : 15;
                attrs[y * 32 + x] = (uint8_t)((bg << 4) | fg);
            }
        }
    } else {
        color_demo_active = false;
        color_mode = 1;
        memset(attrs, 0x0F, sizeof(attrs));
        memset(attrs2, 0xFF, sizeof(attrs2));
        memset(attrs3, 0x0F, sizeof(attrs3));
    }
    video_dirty = true;
}
