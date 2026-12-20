#include "emu.h"

#include <string.h>

#include "z80.h"
#include "roms.h"
#include "romc.h"
#include "ay.h"

#define CPU_HZ 3072000u
#define FRAME_HZ 50u
#define FRAME_CYCLES (CPU_HZ / FRAME_HZ)   // 61440 T-states

#define IO_CTRL_PORT   0x80u
#define ROMC_CTRL_PORT 0x82u
#define DISK_DATA_PORT 0x84u
#define DISK_OFF_PORT  0x85u
#define DISK_SEC_L_PORT 0x86u
#define DISK_SEC_H_PORT 0x87u
#define DISK_CTRL_PORT 0x88u
#define ATTR_BASE      0xE000u

volatile uint8_t gal_keys[GAL_KEY_COUNT];

static uint8_t ram[0x4000];               // 0x2800..0x67FF (16 KB)
static uint8_t attrs[GAL_ATTR_COUNT];     // 0xE000..0xE1FF (bg + top fg)
static uint8_t attrs2[GAL_ATTR_COUNT];    // 0xE200..0xE3FF (mid/bottom fg)
static uint8_t attrs3[GAL_ATTR_COUNT];    // 0xE400..0xE5FF (right-half fg)
static uint8_t bitmap[GAL_BITMAP_SIZE];   // 0xE600..0xFFFF hi-res bitmap RAM
static uint8_t color_mode;                // port 0x80 latch bits 0-3
static uint8_t romc_overlay;              // port 0x82 bit 0: ROM C at 0x0000
static uint8_t disk[GAL_DISK_SIZE];       // 64 KB flash/EEPROM disk (R9)
static uint16_t disk_sec;                 // current sector (0..2047)
static uint8_t disk_off;                  // byte offset within sector (0..255)
static uint8_t disk_err;                  // status bit 3
static bool disk_inited;
static uint16_t disk_dirty_blocks;        // dirty 4 KB flash blocks
static bool disk_commit;                  // DISK_CTRL 0x02 requested
static bool video_dirty;
static bool bitmap_dirty;
static z80 cpu;
static uint32_t target_cycles;

// Read decode table: one pointer per 256-byte page (NULL = unpopulated, reads
// 0xFF). Keyboard 0x2000-0x27FF is handled separately because keys change
// asynchronously from the USB core. Overlay pages 0x00-0x0F are remapped when
// port 0x82 changes.
static const uint8_t *read_pages[256];
static uint8_t *write_pages[256];
static uint8_t ff_page[256];
static uint8_t dummy_page[256];
static uint8_t *const attr_planes[3] = { attrs, attrs2, attrs3 };

static void map_rom_overlay(void) {
    const uint8_t *src = romc_overlay ? GAL_ROM_C : GAL_ROM_A;
    for (unsigned i = 0; i < 16; i++) read_pages[i] = src + i * 256u;
}

static void init_pages(void) {
    for (unsigned i = 0; i < 256; i++) {
        ff_page[i] = 0xFF;
        read_pages[i] = ff_page;
        write_pages[i] = dummy_page;
    }
    // Keyboard page 0x20 is handled by gal_read callback (read_pages NULL).
    read_pages[0x20] = NULL;
    for (unsigned i = 0; i < 16; i++) read_pages[0x10 + i] = GAL_ROM_B + i * 256u;
    // RAM 0x2800-0x67FF: screen pages 0x28-0x29 go through gal_write for
    // dirty tracking; the rest can be written directly.
    for (unsigned i = 0; i < 64; i++) {
        read_pages[0x28 + i] = ram + i * 256u;
        write_pages[0x28 + i] = (i >= 2) ? (ram + i * 256u) : NULL;
    }
    // Attribute planes 0xE000-0xE5FF also need dirty tracking (write NULL).
    for (unsigned i = 0; i < 2; i++) {
        read_pages[0xE0 + i] = attrs + i * 256u;
        read_pages[0xE2 + i] = attrs2 + i * 256u;
        read_pages[0xE4 + i] = attrs3 + i * 256u;
        write_pages[0xE0 + i] = NULL;
        write_pages[0xE2 + i] = NULL;
        write_pages[0xE4 + i] = NULL;
    }
    // Hi-res bitmap 0xE600-0xFFFF (26 pages); writes go through gal_write for
    // dirty tracking, reads are direct.
    for (unsigned i = 0; i < GAL_BITMAP_SIZE / 256u; i++) {
        read_pages[0xE6 + i] = bitmap + i * 256u;
        write_pages[0xE6 + i] = NULL;
    }
    for (unsigned i = 0; i < 32; i++) read_pages[0x80 + i] = GAL_ROM_C + i * 256u;
    map_rom_overlay();
}

static uint8_t gal_read(void *user, uint16_t addr) {
    (void)user;
    if ((unsigned)(addr - 0x2000u) < 0x800u) {
        unsigned k = (unsigned)(addr - 0x2000u);
        return (k < GAL_KEY_COUNT && gal_keys[k]) ? 0xFE : 0xFF;
    }
    const uint8_t *page = read_pages[addr >> 8];
    return page ? page[addr & 0xFFu] : 0xFF;
}

static void gal_write(void *user, uint16_t addr, uint8_t value) {
    (void)user;
    if ((unsigned)(addr - 0x2800u) < 0x4000u) {
        uint16_t off = (uint16_t)(addr - 0x2800u);
        if (off < 512u && ram[off] != value) video_dirty = true;
        ram[off] = value;
    } else if ((unsigned)(addr - ATTR_BASE) < GAL_ATTR_COUNT * 3u) {
        uint16_t off = (uint16_t)(addr - ATTR_BASE);
        uint8_t *plane = attr_planes[off >> 9];
        uint16_t idx = off & (GAL_ATTR_COUNT - 1u);
        if (plane[idx] != value) video_dirty = true;
        plane[idx] = value;
    } else if ((unsigned)(addr - GAL_BITMAP_BASE) < GAL_BITMAP_SIZE) {
        uint16_t off = (uint16_t)(addr - GAL_BITMAP_BASE);
        if (bitmap[off] != value) bitmap_dirty = true;
        bitmap[off] = value;
    }
}

static uint8_t gal_port_in(z80 *z, uint8_t port) {
    (void)z;
    if (port == IO_CTRL_PORT) return color_mode;
    if (port == ROMC_CTRL_PORT) return romc_overlay;
    if (port == DISK_DATA_PORT) {
        if (disk_sec >= GAL_DISK_SECTORS) {
            disk_err = 1;
            return 0xFF;
        }
        uint8_t b = disk[((uint32_t)disk_sec << 8) | disk_off];
        disk_off++;
        if (disk_off == 0) disk_sec++;
        return b;
    }
    if (port == DISK_OFF_PORT) return disk_off;
    if (port == DISK_SEC_L_PORT) return (uint8_t)(disk_sec & 0xFFu);
    if (port == DISK_SEC_H_PORT) return (uint8_t)((disk_sec >> 8) & 0x07u);
    if (port == DISK_CTRL_PORT) {
        // bit0=ready, bit1=writable, bit2=busy(0), bit3=error, bits4..7=cap(0=64KB)
        return (uint8_t)(0x03u | (disk_err ? 0x08u : 0u));
    }
    // AY/YM2149 is write-only on the Galaksija sound interface.
    return 0xFF;
}

static void gal_port_out(z80 *z, uint8_t port, uint8_t value) {
    (void)z;
    if (port == IO_CTRL_PORT) {
        uint8_t next = value & 0x0F;
        if (next != color_mode) {
            video_dirty = true;
            bitmap_dirty = true;
        }
        color_mode = next;
    } else if (port == ROMC_CTRL_PORT) {
        uint8_t next = value & 1;
        if (next != romc_overlay) {
            romc_overlay = next;
            map_rom_overlay();
        }
    } else if (port == DISK_DATA_PORT) {
        if (disk_sec >= GAL_DISK_SECTORS) {
            disk_err = 1;
        } else {
            uint16_t sec = disk_sec;
            disk[((uint32_t)sec << 8) | disk_off] = value;
            disk_dirty_blocks |= (uint16_t)(1u << (sec >> 4));
            disk_off++;
            if (disk_off == 0) disk_sec++;
        }
    } else if (port == DISK_OFF_PORT) {
        disk_off = value;
    } else if (port == DISK_SEC_L_PORT) {
        disk_sec = (uint16_t)((disk_sec & 0xFF00u) | value);
    } else if (port == DISK_SEC_H_PORT) {
        disk_sec = (uint16_t)((disk_sec & 0x00FFu) | (((uint16_t)(value & 0x07u)) << 8));
    } else if (port == DISK_CTRL_PORT) {
        if (value == 0x00) {
            disk_sec = 0;
            disk_off = 0;
            disk_err = 0;
        } else if (value == 0x01) {
            if (disk_sec >= GAL_DISK_SECTORS) {
                disk_err = 1;
            } else {
                uint16_t sec = disk_sec;
                memset(&disk[(uint32_t)sec << 8], 0xFF, GAL_DISK_SECTOR_SIZE);
                disk_dirty_blocks |= (uint16_t)(1u << (sec >> 4));
                disk_off = 0;
            }
        } else if (value == 0x02) {
            disk_err = 0;   // commit/sync to non-volatile storage
            if (disk_dirty_blocks) disk_commit = true;
        } else {
            disk_err = 1;
        }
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
    // Attribute/bitmap SRAM defaults (0x0F/0xFF/0x0F/0x00) are written by
    // ROM C cold boot, matching real hardware where SRAM powers up undefined.
    // Port 0x80 latch presets to 1 in hardware; mirror that reset value here.
    color_mode = 1;
    romc_overlay = 1;   // boot: ROM C first 4 KB responds at 0x0000
    init_pages();
    if (!disk_inited) {
        memset(disk, 0xFF, sizeof(disk));
        disk_inited = true;
        disk_dirty_blocks = 0;
        disk_commit = false;
    }
    disk_sec = 0;
    disk_off = 0;
    disk_err = 0;
    video_dirty = true;
    bitmap_dirty = true;
    ay_reset();

    z80_init(&cpu);
    cpu.read_byte = gal_read;
    cpu.write_byte = gal_write;
    cpu.port_in = gal_port_in;
    cpu.port_out = gal_port_out;
    cpu.read_pages = read_pages;
    cpu.write_pages = write_pages;
    target_cycles = 0;
}

void gal_run_frame(void) {
    target_cycles += FRAME_CYCLES;
    z80_gen_int(&cpu, 0xFF);
    // Signed difference handles the 32-bit cycle counter wrapping (~23 min).
    z80_run_until(&cpu, target_cycles);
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

const uint8_t *gal_bitmap(void) {
    return bitmap;
}

bool gal_bitmap_dirty(void) {
    return bitmap_dirty;
}

void gal_clear_bitmap_dirty(void) {
    bitmap_dirty = false;
}

void gal_mem_write(uint16_t addr, uint8_t value) {
    gal_write(NULL, addr, value);
}

void gal_warm_start(void) {
    // .GTP loader transport: return to a clean @'READY prompt instead of
    // printing a second prompt below the boot screen. 0x2A68 is ROM A's
    // screen cursor pointer (row 0, column 0 = 0x2800).
    for (uint16_t a = 0x2800; a < 0x2A00; a++) gal_write(NULL, a, ' ');
    gal_write(NULL, 0x2A68, 0x00);
    gal_write(NULL, 0x2A69, 0x28);
    cpu.pc = 0x0317;   // Galaksija BASIC warm start entry point
}

void gal_disk_format(void) {
    memset(disk, 0xFF, sizeof(disk));
    disk_inited = true;
    disk_dirty_blocks = 0xFFFFu;
    disk_commit = false;
    disk_sec = 0;
    disk_off = 0;
    disk_err = 0;
}

const uint8_t *gal_disk_data(void) {
    return disk;
}

uint32_t gal_disk_size(void) {
    return GAL_DISK_SIZE;
}

void gal_disk_load(const uint8_t *data, uint32_t len) {
    if (len > GAL_DISK_SIZE) len = GAL_DISK_SIZE;
    memset(disk, 0xFF, sizeof(disk));
    if (data && len) memcpy(disk, data, len);
    disk_inited = true;
    disk_dirty_blocks = 0;
    disk_commit = false;
    disk_sec = 0;
    disk_off = 0;
    disk_err = 0;
}

bool gal_disk_commit_pending(void) {
    return disk_commit;
}

void gal_disk_clear_commit(void) {
    disk_commit = false;
}

uint16_t gal_disk_dirty_blocks(void) {
    return disk_dirty_blocks;
}

void gal_disk_clear_dirty(void) {
    disk_dirty_blocks = 0;
}
