#ifndef GAL_EMU_H
#define GAL_EMU_H

#include <stdint.h>
#include <stdbool.h>

// Galaksija 1-compatible emulation core (Z80A @ 3.072 MHz, 4 KB ROM A,
// 4 KB ROM B, 6 KB Galaksija 1 base RAM at 0x2800-0x3FFF extended to
// 16 KB total in Galaksija 2.0 at 0x2800-0x67FF, 54-key keyboard at
// 0x2000+code).
//
// Galaksija 2.0 extensions (look enabled by default, old software unaffected):
//   I/O port 0x80: bit 0 = colour mode enable (0 = legacy mono view)
//                  bit 1 = 3-band foreground attribute mode (tricolor text)
//                  bit 2 = right-half foreground override (uses attr3 plane)
//                  bit 3 = hi-res 256x208 bitmap mode (uses bitmap RAM)
//   Memory 0xE000-0xE1FF: 512 primary colour attributes, one per 32x16 cell
//     low nibble = top-band foreground 0..15, high nibble = background 0..15
//   Memory 0xE200-0xE3FF: 512 secondary attributes (used when port bit 1 = 1)
//     low nibble = middle-band foreground, high nibble = bottom-band foreground
//     Glyph pixel rows 0-3 use top, 4-8 middle, 9-12 bottom foreground.
//   Memory 0xE400-0xE5FF: 512 tertiary attributes
//     low nibble = foreground for glyph pixel columns 4-7 (right half) when
//     port bit 2 = 1; high nibble reserved (0). Reset low nibble = 15.
//   Memory 0xE600-0xFFFF: 6656-byte hi-res bitmap RAM, 32 bytes x 208 rows,
//     MSB = leftmost pixel; uses primary attr cell colours when port bit 3 = 1.
//     Reset all 0x00.
//     Palette: standard 16-colour RGB (black, blue, red, magenta, green, cyan,
//     yellow, light grey, then their bright variants).

#define GAL_KEY_COUNT 54
#define GAL_ATTR_COUNT 512
#define GAL_BITMAP_BASE 0xE600u
#define GAL_BITMAP_SIZE 6656u                 // 32 bytes x 208 rows
#define GAL_DISK_SECTORS 256u
#define GAL_DISK_SECTOR_SIZE 256u
#define GAL_DISK_SIZE (GAL_DISK_SECTORS * GAL_DISK_SECTOR_SIZE)
#define GAL_DISK_BLOCK_SIZE 4096u
#define GAL_DISK_BLOCKS (GAL_DISK_SIZE / GAL_DISK_BLOCK_SIZE)

extern volatile uint8_t gal_keys[GAL_KEY_COUNT];   // 1 = pressed

void gal_reset(void);
void gal_run_frame(void);                          // 50 Hz frame (61440 T-states)
const uint8_t *gal_screen(void);                    // 32 x 16 character buffer
const uint8_t *gal_attrs(void);                     // 512 primary attribute bytes
const uint8_t *gal_attrs2(void);                    // 512 secondary band bytes
const uint8_t *gal_attrs3(void);                    // 512 right-half override bytes
int gal_color_mode(void);                           // port 0x80 latch bits 0-3
bool gal_video_dirty(void);                         // screen/attrs/mode changed
void gal_clear_video_dirty(void);
const uint8_t *gal_bitmap(void);                    // 6656-byte hi-res bitmap
bool gal_bitmap_dirty(void);
void gal_clear_bitmap_dirty(void);
void gal_mem_write(uint16_t addr, uint8_t value);   // loader write (RAM/attrs)
void gal_warm_start(void);                          // jump to BASIC warm start 0x0317
void gal_disk_format(void);                         // erase flash disk to 0xFF
const uint8_t *gal_disk_data(void);                 // 64 KB disk image
uint32_t gal_disk_size(void);
void gal_disk_load(const uint8_t *data, uint32_t len);
bool gal_disk_commit_pending(void);
void gal_disk_clear_commit(void);
uint16_t gal_disk_dirty_blocks(void);
void gal_disk_clear_dirty(void);

#endif
