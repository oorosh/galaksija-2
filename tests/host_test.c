// Galaksija 2.0 host-side regression and conformance tests (R13).
//
// Runs the real machine core (firmware/src/emu.c, z80.c, ay.c) on the host, so
// a broken change fails here instead of on the board. No Pico SDK needed:
//   ./tests/run.sh
//
// Checks:
//   1. boot      - ROM A/B boot to the READY prompt
//   2. basic     - keyboard matrix + BASIC: PRINT 1+1 -> 2
//   3. loader    - real .gtp load via gal_mem_write + warm start, then RUN
//   4. colour    - port 0x80 + the three attribute planes, from Z80 code
//   5. sound     - YM2149 ports 0x00/0x01 change the rendered PCM
//   6. romc      - ROM C at 0x8000-0x9FFF, boot overlay port 0x82
//   7. BASIC 2.0 - SOUND/PLAY/COLOR/PLOT/LINE/CIRCLE in ROM C
//   8. romc gfx  - ROM C graphics keyword table/handlers conformance
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

#include "../firmware/src/emu.h"
#include "../firmware/src/ay.h"

static int failures;

static void check(int cond, const char *what) {
    printf("%s %s\n", cond ? "ok  " : "FAIL", what);
    if (!cond) failures++;
}

// --- keyboard ------------------------------------------------------------
// Matrix codes match web/app.js: a-z = 1..26, 0-9 = 32..41, Enter = 48,
// space = 31, shift = 53.
static int key_code(char c, int *shift) {
    *shift = 0;
    if (c >= 'a' && c <= 'z') return c - 'a' + 1;
    if (c >= 'A' && c <= 'Z') return c - 'A' + 1;   // letters are unshifted
    if (c >= '0' && c <= '9') return 32 + (c - '0');
    switch (c) {
        case ' ': return 31;
        case ';': return 42;
        case ':': return 43;
        case ',': return 44;
        case '=': return 45;
        case '.': return 46;
        case '/': return 47;
        case '\n': return 48;
        case '+': *shift = 1; return 42;
        case '(': *shift = 1; return 40;
        case ')': *shift = 1; return 41;
        case '"': *shift = 1; return 34;
        case '!': *shift = 1; return 33;
        case '-': *shift = 1; return 45;
        default: return 0;
    }
}

static void frames(int n) {
    while (n-- > 0) gal_run_frame();
}

static void press(int code, int shift) {
    if (shift) gal_keys[53] = 1;
    if (code) gal_keys[code] = 1;
    frames(4);                     // >60 ms, like the firmware's min hold
    if (code) gal_keys[code] = 0;
    if (shift) gal_keys[53] = 0;
    frames(2);
}

static void type_text(const char *s) {
    for (; *s; s++) {
        int shift = 0;
        int code = key_code(*s, &shift);
        press(code, shift);
    }
}

// --- screen --------------------------------------------------------------
static int screen_has(const char *needle) {
    char row[33];
    const uint8_t *s = gal_screen();
    for (int y = 0; y < 16; y++) {
        for (int x = 0; x < 32; x++) {
            uint8_t c = s[y * 32 + x] & 0x7F;
            row[x] = (c >= 32 && c < 127) ? (char)c : ' ';
        }
        row[32] = 0;
        if (strstr(row, needle)) return 1;
    }
    return 0;
}

static void dump_screen(void) {
    char row[33];
    const uint8_t *s = gal_screen();
    for (int y = 0; y < 16; y++) {
        for (int x = 0; x < 32; x++) {
            uint8_t c = s[y * 32 + x] & 0x7F;
            row[x] = (c >= 32 && c < 127) ? (char)c : ' ';
        }
        row[32] = 0;
        printf("|%s|\n", row);
    }
}

// --- .gtp loader (modern multi-block and legacy single-block) ------------
// Same rules as web/app.js: 256-byte header, blocks of [len_lo len_hi addr_lo
// addr_hi data... checksum], a block with len 0 ends the tape. A checksum-only
// block is allowed.
static int load_gtp(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    fseek(f, 0, SEEK_SET);
    uint8_t *buf = malloc((size_t)size);
    if (!buf || fread(buf, 1, (size_t)size, f) != (size_t)size) {
        fclose(f);
        free(buf);
        return 0;
    }
    fclose(f);

    // Records: type (u8), len (u32le), payload. Type 0/1 = data block with
    // payload A5, start16, stop16, data, checksum[, dummy]; type 16 = name.
    long p = 0;
    int blocks = 0;
    while (p + 5 <= size) {
        int type = buf[p];
        uint32_t len = (uint32_t)buf[p + 1] | ((uint32_t)buf[p + 2] << 8) |
                       ((uint32_t)buf[p + 3] << 16) | ((uint32_t)buf[p + 4] << 24);
        p += 5;
        if (p + (long)len > size) { free(buf); return 0; }
        if (type == 0 || type == 1) {
            if (len < 7 || buf[p] != 0xA5) { free(buf); return 0; }
            int start = buf[p + 1] | (buf[p + 2] << 8);
            int stop = buf[p + 3] | (buf[p + 4] << 8);
            int n = stop - start;
            if (stop < start || (long)n + 6 > (long)len) { free(buf); return 0; }
            for (int i = 0; i < n; i++)
                gal_mem_write((uint16_t)(start + i), buf[p + 5 + i]);
            blocks++;
        }
        p += (long)len;
        if (p == size) break;
    }
    free(buf);
    return blocks > 0;
}

// --- Z80 conformance programs -------------------------------------------
// Real Galaksija 2.0 programs: load them with the normal loader, then run them
// with BASIC's USR() function. That works in the emulator and on real
// hardware. `--emit DIR` writes them as .gtp files for the GALAKSIJA2 drive.
#define CONF_COLOUR_ADDR 0x3000
#define CONF_SOUND_ADDR  0x3100
#define CONF_ROMC_ADDR   0x3200
#define CONF_GFX_ADDR    0x3300
#define CONF_DISK_ADDR   0x3400
#define CONF_BITMAP_ADDR 0x3500

// Colour: port 0x80 = 7 (colour + 3-band + right half), one byte into each
// attribute plane, then DI/HALT so it never returns to BASIC.
static const uint8_t conf_colour[] = {
    0x3E, 0x07, 0xD3, 0x80,             // LD A,7     / OUT (0x80),A
    0x21, 0x00, 0xE0, 0x36, 0x2F,       // LD HL,E000 / LD (HL),2F
    0x21, 0x00, 0xE2, 0x36, 0x9A,       // LD HL,E200 / LD (HL),9A
    0x21, 0x00, 0xE4, 0x36, 0x0E,       // LD HL,E400 / LD (HL),0E
    0xF3, 0x76,                         // DI / HALT
};

// Sound: tone A period 0x00FE, volume 15, mixer with tone A on, then DI/HALT.
static const uint8_t conf_sound[] = {
    0x3E, 0x00, 0xD3, 0x00,             // LD A,00 / OUT (0),A  select R0
    0x3E, 0xFE, 0xD3, 0x01,             // LD A,FE / OUT (1),A  R0 = FE
    0x3E, 0x08, 0xD3, 0x00,             // LD A,08 / OUT (0),A  select R8
    0x3E, 0x0F, 0xD3, 0x01,             // LD A,0F / OUT (1),A  volume A
    0x3E, 0x07, 0xD3, 0x00,             // LD A,07 / OUT (0),A  select R7
    0x3E, 0x3E, 0xD3, 0x01,             // LD A,3E / OUT (1),A  mixer
    0xF3, 0x76,                         // DI / HALT
};

// ROM C: check the extension ROM mapping at 0x8000 and the port 0x82 boot
// overlay at 0x0000 (bit 0 = 1 shows ROM C's first 4 KB, 0 restores ROM A;
// ROM B at 0x1000 never moves). Pass -> port 0x80 = 7; fail -> 0.
static const uint8_t conf_romc[] = {
    0x3E, 0x00, 0xD3, 0x82,             // LD A,0 / OUT (0x82),A
    0xDB, 0x82, 0xB7, 0x20, 0x3E,       // IN A,(82) / OR A / JR NZ,fail
    0x3A, 0x00, 0x00, 0xFE, 0xF3,       // LD A,(0000) / CP F3 (ROM A)
    0x20, 0x37,                         // JR NZ,fail
    0x3A, 0x00, 0x10, 0xFE, 0x2A,       // LD A,(1000) / CP 2A (ROM B)
    0x20, 0x30,                         // JR NZ,fail
    0x3A, 0x00, 0x80, 0xFE, 0xC3,       // LD A,(8000) / CP C3 (ROM C)
    0x20, 0x29,                         // JR NZ,fail
    0x3E, 0x01, 0xD3, 0x82,             // LD A,1 / OUT (0x82),A
    0xDB, 0x82, 0xFE, 0x01,             // IN A,(82) / CP 1
    0x20, 0x1F,                         // JR NZ,fail
    0x3A, 0x00, 0x00, 0xFE, 0xC3,       // LD A,(0000) / CP C3 (ROM C overlay)
    0x20, 0x18,                         // JR NZ,fail
    0x3A, 0x00, 0x10, 0xFE, 0x2A,       // LD A,(1000) / CP 2A (ROM B still)
    0x20, 0x11,                         // JR NZ,fail
    0x3E, 0x00, 0xD3, 0x82,             // LD A,0 / OUT (0x82),A
    0x3A, 0x00, 0x00, 0xFE, 0xF3,       // LD A,(0000) / CP F3 (ROM A again)
    0x20, 0x06,                         // JR NZ,fail
    0x3E, 0x07, 0xD3, 0x80,             // LD A,7 / OUT (0x80),A (pass)
    0xF3, 0x76,                         // DI / HALT
    0xAF, 0xD3, 0x80, 0xF3, 0x76,       // fail: XOR A / OUT (0x80),A / DI / HALT
};

// ROM C graphics conformance: checks the COLOR/PLOT/LINE/CIRCLE keyword
// table entries (page selectors 4-7), handler entry bytes, block mask table
// and block-coordinate Y lookup. Pass -> port 0x80 = 7; fail -> 0.
static const uint8_t conf_gfx[] = {
    0x3A, 0x0D, 0x81, 0xFE, 0x43, 0xC2, 0x76, 0x00, 0x3A, 0x12, 0x81, 0xFE, 0xA4, 0xC2, 0x6E, 0x00,
    0x3A, 0x14, 0x81, 0xFE, 0x50, 0xC2, 0x66, 0x00, 0x3A, 0x18, 0x81, 0xFE, 0xA5, 0xC2, 0x5E, 0x00,
    0x3A, 0x1A, 0x81, 0xFE, 0x4C, 0xC2, 0x56, 0x00, 0x3A, 0x1E, 0x81, 0xFE, 0xA6, 0xC2, 0x4E, 0x00,
    0x3A, 0x20, 0x81, 0xFE, 0x43, 0xC2, 0x46, 0x00, 0x3A, 0x26, 0x81, 0xFE, 0xA7, 0xC2, 0x3E, 0x00,
    0x3A, 0x00, 0x90, 0xFE, 0xCF, 0xC2, 0x36, 0x00, 0x3A, 0x00, 0x94, 0xFE, 0xDB, 0xC2, 0x2E, 0x00,
    0x3A, 0x00, 0x98, 0xFE, 0xDB, 0xC2, 0x26, 0x00, 0x3A, 0x00, 0x9C, 0xFE, 0xDB, 0xC2, 0x1E, 0x00,
    0x3A, 0x03, 0x9E, 0xFE, 0x08, 0xC2, 0x16, 0x00, 0x3A, 0x05, 0x9F, 0xFE, 0x02, 0xC2, 0x0E, 0x00,
    0x3A, 0x08, 0x9F, 0xFE, 0x04, 0xC2, 0x06, 0x00, 0x3E, 0x07, 0xD3, 0x80, 0xF3, 0x76, 0xAF, 0xD3,
    0x80, 0xF3, 0x76,
};

// Flash disk (R9): check status port 0x88, seek/write/wrap across sector
// 200:254..201:1, read back, erase sector 200, error bit on bad command 0x7F
// and clear on 0x00. Pass -> port 0x80 = 7; fail -> 0.
static const uint8_t conf_disk[] = {
    0xDB, 0x88, 0xE6, 0x0F, 0xFE, 0x03, 0x20, 0x6A, 0xAF, 0xD3, 0x87, 0x3E, 0xC8, 0xD3, 0x86, 0x3E,
    0xFE, 0xD3, 0x85, 0x3E, 0x5A, 0xD3, 0x84, 0x3E, 0xA5, 0xD3, 0x84, 0x3E, 0x3C, 0xD3, 0x84, 0xDB,
    0x86, 0xFE, 0xC9, 0x20, 0x4D, 0xDB, 0x85, 0xFE, 0x01, 0x20, 0x47, 0x3E, 0xC8, 0xD3, 0x86, 0x3E,
    0xFE, 0xD3, 0x85, 0xDB, 0x84, 0xFE, 0x5A, 0x20, 0x39, 0xDB, 0x84, 0xFE, 0xA5, 0x20, 0x33, 0xDB,
    0x84, 0xFE, 0x3C, 0x20, 0x2D, 0x3E, 0xC8, 0xD3, 0x86, 0x3E, 0x01, 0xD3, 0x88, 0x3E, 0xFE, 0xD3,
    0x85, 0xDB, 0x84, 0xFE, 0xFF, 0x20, 0x1B, 0x3E, 0x7F, 0xD3, 0x88, 0xDB, 0x88, 0xE6, 0x08, 0xFE,
    0x08, 0x20, 0x0F, 0xAF, 0xD3, 0x88, 0xDB, 0x88, 0xE6, 0x08, 0x20, 0x06, 0x3E, 0x07, 0xD3, 0x80,
    0xF3, 0x76, 0xAF, 0xD3, 0x80, 0xF3, 0x76,
};

// Hi-res bitmap: check 0xE600/0xFFFF bitmap RAM R/W, enable bitmap+colour via
// port 0x80 = 0x09 and read it back; pass leaves mode 0x09, fail sets 0x01.
static const uint8_t conf_bitmap[] = {
    0x21, 0x00, 0xE6, 0x3E, 0xAA, 0x77, 0x7E, 0xFE, 0xAA, 0x20, 0x1D,
    0x21, 0xFF, 0xFF, 0x3E, 0x55, 0x77, 0x7E, 0xFE, 0x55, 0x20, 0x12,
    0x21, 0x00, 0xE0, 0x3E, 0x2F, 0x77, 0x3E, 0x09, 0xD3, 0x80, 0xDB,
    0x80, 0xFE, 0x09, 0x20, 0x02, 0xF3, 0x76,
    0x3E, 0x01, 0xD3, 0x80, 0xF3, 0x76,
};

static void load_code(uint16_t addr, const uint8_t *code, unsigned n) {
    for (unsigned i = 0; i < n; i++) gal_mem_write((uint16_t)(addr + i), code[i]);
}

static void put32(FILE *f, uint32_t v) {
    fputc((int)(v & 0xFF), f);
    fputc((int)((v >> 8) & 0xFF), f);
    fputc((int)((v >> 16) & 0xFF), f);
    fputc((int)((v >> 24) & 0xFF), f);
}

static int emit_gtp(const char *path, const char *name, uint16_t addr,
                    const uint8_t *data, unsigned n) {
    FILE *f = fopen(path, "wb");
    if (!f) return 0;
    uint32_t len = (uint32_t)strlen(name) + 1;
    fputc(16, f); put32(f, len); fwrite(name, 1, len, f);
    len = 5 + n + 2;
    fputc(0, f); put32(f, len);
    fputc(0xA5, f);
    fputc(addr & 0xFF, f); fputc(addr >> 8, f);
    uint16_t stop = (uint16_t)(addr + n);
    fputc(stop & 0xFF, f); fputc(stop >> 8, f);
    fwrite(data, 1, n, f);
    uint8_t sum = 0;
    for (unsigned i = 0; i < n; i++) sum = (uint8_t)(sum + data[i]);
    fputc(sum ^ 0xFF, f);
    fputc(0, f);
    fclose(f);
    return 1;
}

static void emit_all(const char *dir) {
    char path[512];
    snprintf(path, sizeof(path), "%s/conf_colour.gtp", dir);
    if (emit_gtp(path, "CONF COLOUR", CONF_COLOUR_ADDR, conf_colour,
                 sizeof(conf_colour)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_COLOUR_ADDR);
    snprintf(path, sizeof(path), "%s/conf_sound.gtp", dir);
    if (emit_gtp(path, "CONF SOUND", CONF_SOUND_ADDR, conf_sound,
                 sizeof(conf_sound)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_SOUND_ADDR);
    snprintf(path, sizeof(path), "%s/conf_romc.gtp", dir);
    if (emit_gtp(path, "CONF ROMC", CONF_ROMC_ADDR, conf_romc,
                 sizeof(conf_romc)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_ROMC_ADDR);
    snprintf(path, sizeof(path), "%s/conf_gfx.gtp", dir);
    if (emit_gtp(path, "CONF GFX", CONF_GFX_ADDR, conf_gfx,
                 sizeof(conf_gfx)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_GFX_ADDR);
    snprintf(path, sizeof(path), "%s/conf_disk.gtp", dir);
    if (emit_gtp(path, "CONF DISK", CONF_DISK_ADDR, conf_disk,
                 sizeof(conf_disk)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_DISK_ADDR);
    snprintf(path, sizeof(path), "%s/conf_bitmap.gtp", dir);
    if (emit_gtp(path, "CONF BITMAP", CONF_BITMAP_ADDR, conf_bitmap,
                 sizeof(conf_bitmap)))
        printf("wrote %s - load it, then type A=USR(%u)\n", path, CONF_BITMAP_ADDR);
}

// --- tests ---------------------------------------------------------------
static void boot(void) {
    gal_reset();
    frames(60);
}

static void test_boot(void) {
    boot();
    check(screen_has("READY"), "boot: ROM A/B reach the READY prompt");
    if (!screen_has("READY")) dump_screen();
}

static void test_video_init(void) {
    boot();
    // Simulate real SRAM still holding garbage at power-on/reset and verify
    // ROM C cold boot initialises the documented video RAM defaults.
    for (unsigned i = 0; i < GAL_ATTR_COUNT; i++) {
        gal_mem_write((uint16_t)(0xE000u + i), 0x5A);
        gal_mem_write((uint16_t)(0xE200u + i), 0xA5);
        gal_mem_write((uint16_t)(0xE400u + i), 0x33);
    }
    for (unsigned i = 0; i < GAL_BITMAP_SIZE; i++)
        gal_mem_write((uint16_t)(GAL_BITMAP_BASE + i), 0xCC);
    gal_reset();
    frames(60);
    check(gal_attrs()[0] == 0x0F && gal_attrs()[511] == 0x0F &&
          gal_attrs2()[0] == 0xFF && gal_attrs2()[511] == 0xFF &&
          gal_attrs3()[0] == 0x0F && gal_attrs3()[511] == 0x0F &&
          gal_bitmap()[0] == 0x00 &&
          gal_bitmap()[GAL_BITMAP_SIZE - 1] == 0x00 &&
          gal_color_mode() == 1 && screen_has("READY"),
          "boot: ROM C clears video attr/bitmap defaults");
}

static void test_basic(void) {
    boot();
    type_text("PRINT 1+1\n");
    frames(10);
    check(screen_has("2"), "basic: PRINT 1+1 prints 2");
    if (!screen_has("2")) dump_screen();
}

static void test_loader(void) {
    boot();
    check(load_gtp("assets/software/TetrisPlus2.gtp"),
          "loader: TetrisPlus2.gtp parses and loads");
    gal_warm_start();
    frames(20);
    check(gal_screen()[0] == '@' && gal_screen()[32] == '>' &&
          gal_screen()[64] == ' ',
          "loader: warm start shows a single clean READY prompt at top");
    if (gal_screen()[0] != '@' || gal_screen()[64] != ' ') dump_screen();
    type_text("RUN\n");
    frames(150);                              // 3 s of game time
    int up = screen_has("LEVEL") || screen_has("NEXT");
    check(up, "loader: TetrisPlus2.gtp runs and draws its UI");
    if (!up) dump_screen();
}

// A classic (unmodified Galaksija 1) program from the collection: this is the
// "old software still runs" half of the regression suite.
static void test_classic(void) {
    boot();
    check(load_gtp("assets/software/Asteroidi.gtp"),
          "classic: Asteroidi.gtp parses and loads");
    gal_warm_start();
    frames(20);
    type_text("RUN\n");
    frames(120);
    int up = screen_has("A S T E R O I D I");
    check(up, "classic: Asteroidi.gtp runs unchanged");
    if (!up) dump_screen();
}

static void test_flappy(void) {
    boot();
    check(load_gtp("assets/software/FlappyBird2.gtp"),
          "flappy: FlappyBird2.gtp parses and loads");
    gal_warm_start();
    frames(20);
    type_text("RUN\n");
    frames(30);
    check(screen_has("FLAPPY BIRD"), "flappy: title screen prints FLAPPY BIRD");
    if (!screen_has("FLAPPY BIRD")) { dump_screen(); return; }

    press(31, 0);                             // Space starts the game
    frames(10);
    int started = !screen_has("FLAPPY BIRD") && gal_color_mode() == 3 &&
                  gal_screen()[15 * 32] == 0x83 && gal_attrs()[15 * 32] == 0x64;
    check(started, "flappy: game starts, colour mode and ground drawn");
    if (!started) dump_screen();

    frames(80);                               // no flaps -> hits the ground
    check(screen_has("GAME OVER"), "flappy: bird crash shows GAME OVER");
    if (!screen_has("GAME OVER")) dump_screen();

    press(31, 0);                             // Space retries
    frames(10);
    check(!screen_has("GAME OVER") && screen_has("0"),
          "flappy: Space retries and score HUD returns");
    if (screen_has("GAME OVER")) dump_screen();

    gal_keys[31] = 1;                         // fresh press -> flap SFX
    gal_run_frame();
    gal_keys[31] = 0;
    int sfx_on = ay_get_reg(7) == 0xFE && ay_get_reg(8) > 0;
    check(sfx_on, "flappy: flap triggers YM2149 tone A SFX");
    if (!sfx_on) printf("  R7=%02X R8=%u\n", ay_get_reg(7), ay_get_reg(8));

    press(49, 0);                             // BRK exits to BASIC
    frames(20);
    check(screen_has("READY") && gal_screen()[0] == '@' &&
          gal_screen()[32] == '>' && gal_screen()[64] == ' ' &&
          gal_attrs()[0] == 0x0F &&
          gal_color_mode() == 1 && ay_get_reg(8) == 0,
          "flappy: BRK exits to top READY, restores attributes and mutes AY");
    if (!screen_has("READY") || gal_screen()[0] != '@') dump_screen();
}

static void test_jetpack(void) {
    boot();
    check(load_gtp("assets/software/JetpackJoyride.gtp"),
          "jetpack: JetpackJoyride.gtp parses and loads");
    gal_warm_start();
    frames(20);
    type_text("RUN\n");
    frames(30);
    check(screen_has("JETPACK JOYRIDE"),
          "jetpack: title screen prints JETPACK JOYRIDE");
    if (!screen_has("JETPACK JOYRIDE")) { dump_screen(); return; }

    press(31, 0);                             // Space starts the game
    frames(10);
    int started = !screen_has("JETPACK JOYRIDE") && gal_color_mode() == 3 &&
                  gal_screen()[15 * 32] == 0x8B && gal_attrs()[15 * 32] == 0x8E &&
                  gal_screen()[15 * 32 + 1] == 0xB4 &&
                  gal_screen()[13] == 0xBC;
    check(started, "jetpack: game starts, colour mode and hazard ground drawn");
    if (!started) dump_screen();

    frames(80);                               // no thrust -> hits the ground
    check(screen_has("GAME OVER"), "jetpack: crash shows GAME OVER");
    if (!screen_has("GAME OVER")) dump_screen();

    press(31, 0);                             // Space retries
    frames(10);
    int retried = !screen_has("GAME OVER") && gal_screen()[15 * 32] == 0x8B &&
                  gal_screen()[16] >= '0' && gal_screen()[16] <= '9';
    check(retried, "jetpack: Space retries and score HUD returns");
    if (!retried) dump_screen();

    gal_keys[31] = 1;                         // hold Space -> engine rumble
    frames(2);
    int sfx_on = ay_get_reg(7) == 0xFE && ay_get_reg(8) > 0;
    check(sfx_on, "jetpack: thrust triggers YM2149 engine SFX");
    if (!sfx_on) printf("  R7=%02X R8=%u\n", ay_get_reg(7), ay_get_reg(8));

    press(49, 0);                             // BRK exits to BASIC
    frames(20);
    check(screen_has("READY") && gal_screen()[0] == '@' &&
          gal_screen()[32] == '>' && gal_screen()[64] == ' ' &&
          gal_attrs()[0] == 0x0F &&
          gal_color_mode() == 1 && ay_get_reg(8) == 0,
          "jetpack: BRK exits to top READY, restores attributes and mutes AY");
    if (!screen_has("READY") || gal_screen()[0] != '@') dump_screen();
}

static void test_colour(void) {
    boot();
    load_code(CONF_COLOUR_ADDR, conf_colour, sizeof(conf_colour));
    type_text("A=USR(12288)\n");              // 12288 = 0x3000
    frames(20);
    check(gal_color_mode() == 7, "colour: port 0x80 latch reads back 0x07");
    check(gal_attrs()[0] == 0x2F, "colour: primary plane write 0x2F");
    check(gal_attrs2()[0] == 0x9A, "colour: secondary plane write 0x9A");
    check(gal_attrs3()[0] == 0x0E, "colour: tertiary plane write 0x0E");
}

static void test_sound(void) {
    static int16_t buf[441];
    boot();
    ay_render(buf, 441);
    int silent = 1;
    for (int i = 0; i < 441; i++) if (buf[i]) silent = 0;
    check(silent, "sound: YM2149 is silent after reset");

    load_code(CONF_SOUND_ADDR, conf_sound, sizeof(conf_sound));
    type_text("A=USR(12544)\n");              // 12544 = 0x3100
    frames(20);
    ay_render(buf, 441);
    int peak = 0;
    for (int i = 0; i < 441; i++) if (buf[i] > peak) peak = buf[i];
    check(peak > 100, "sound: Z80 tone A through ports 0x00/0x01 produces PCM");

    // Verify 17-bit LFSR noise generator produces varying non-zero PCM.
    ay_reset();
    ay_select(6); ay_write(1);                // noise period 1
    ay_select(7); ay_write(0x37);             // enable noise on channel A only
    ay_select(8); ay_write(15);               // max fixed volume on channel A
    ay_render(buf, 441);
    int n_nonzero = 0, n_transitions = 0;
    for (int i = 0; i < 441; i++) {
        if (buf[i] > 100) n_nonzero++;
        if (i > 0 && buf[i] != buf[i - 1]) n_transitions++;
    }
    check(n_nonzero > 50 && n_transitions > 20,
          "sound: YM2149 17-bit LFSR noise produces varying PCM");
}

static void test_romc(void) {
    boot();
    load_code(CONF_ROMC_ADDR, conf_romc, sizeof(conf_romc));
    type_text("A=USR(12800)\n");              // 12800 = 0x3200
    frames(20);
    check(gal_color_mode() == 7, "romc: ROM C at 0x8000 and port 0x82 overlay");
    if (gal_color_mode() != 7) {
        printf("  color_mode=%d (expected 7)\n", gal_color_mode());
        dump_screen();
    }
}

static void test_basic_romc(void) {
    static int16_t buf[441];
    boot();
    type_text("SOUND 0,180\nSOUND 1,1\nSOUND 8,15\nSOUND 7,62\n");
    frames(10);
    int snd_ok = ay_get_reg(0) == 180 && ay_get_reg(1) == 1 &&
                 ay_get_reg(8) == 15 && ay_get_reg(7) == 62;
    check(snd_ok, "romc: BASIC SOUND reg,data writes YM2149 registers");
    if (!snd_ok) {
        printf("  R0=%u R1=%u R7=%u R8=%u\n", ay_get_reg(0), ay_get_reg(1),
               ay_get_reg(7), ay_get_reg(8));
        dump_screen();
    }
    int peak = 0;
    ay_render(buf, 441);
    for (int i = 0; i < 441; i++) if (buf[i] > peak) peak = buf[i];
    check(peak > 100, "romc: BASIC SOUND produces PCM tone");

    type_text("PLAY 1,60,25\n");              // channel B, MIDI 60, 25 ticks
    // Still inside PLAY's 25-frame wait: tone B on, period 734 (0x02DE).
    int play_ok = ay_get_reg(2) == 0xDE && ay_get_reg(3) == 0x02 &&
                  ay_get_reg(7) == 0x3D && ay_get_reg(9) == 15;
    check(play_ok, "romc: BASIC PLAY sets tone/mixer/volume while playing");
    if (!play_ok) {
        printf("  R2=%02X R3=%02X R7=%02X R9=%u\n", ay_get_reg(2),
               ay_get_reg(3), ay_get_reg(7), ay_get_reg(9));
        dump_screen();
    }
    frames(60);
    check(ay_get_reg(8) == 0 && ay_get_reg(9) == 0 && ay_get_reg(10) == 0,
          "romc: BASIC PLAY mutes after duration");
    check(!screen_has("WHAT?"), "romc: BASIC PLAY returns cleanly to BASIC");
}

static void test_gfx_romc(void) {
    boot();
    load_code(CONF_GFX_ADDR, conf_gfx, sizeof(conf_gfx));
    type_text("A=USR(13056)\n");             // 13056 = 0x3300
    frames(20);
    check(gal_color_mode() == 7, "romc: graphics keyword table/handlers conformance");
    if (gal_color_mode() != 7) {
        printf("  color_mode=%d (expected 7)\n", gal_color_mode());
        dump_screen();
    }
}

static void test_bitmap(void) {
    boot();
    load_code(CONF_BITMAP_ADDR, conf_bitmap, sizeof(conf_bitmap));
    type_text("A=USR(13568)\n");             // 13568 = 0x3500
    frames(20);
    check(gal_color_mode() == 0x09,
          "bitmap: port 0x80 bit 3 enables hi-res mode");
    check(gal_bitmap()[0] == 0xAA,
          "bitmap: RAM write/read at 0xE600");
    check(gal_bitmap()[GAL_BITMAP_SIZE - 1] == 0x55,
          "bitmap: RAM write/read at 0xFFFF");
    check(gal_attrs()[0] == 0x2F,
          "bitmap: primary attribute plane still writable");
}

static void test_bitmap_demo(void) {
    boot();
    check(load_gtp("assets/software/BitmapDemo.gtp"),
          "bitmap demo: BitmapDemo.gtp parses and loads");
    gal_warm_start();
    frames(20);
    type_text("RUN\n");
    frames(50);
    check(gal_color_mode() == 0x09, "bitmap demo: enables colour bitmap mode");
    check(gal_bitmap()[0] == 0xAA &&
          gal_bitmap()[GAL_BITMAP_SIZE - 1] == 0x55,
          "bitmap demo: checkerboard fills bitmap RAM");
    check(gal_attrs()[0] == 0x08 && gal_attrs()[7 * 32 + 9] == 0x0F,
          "bitmap demo: colour bands and text row attrs");
    check(gal_bitmap()[(7 * 13 + 3) * 32 + 9] == 0x1E,
          "bitmap demo: title glyph drawn in bitmap");
    press(49, 0);                             // BRK exits
    frames(20);
    check(gal_color_mode() == 1 && gal_attrs()[0] == 0x0F &&
          gal_screen()[0] == '@' && gal_screen()[32] == '>' &&
          gal_screen()[64] == ' ',
          "bitmap demo: BRK exits to top READY, restores text mode/attrs");
}

static void test_basic_gfx(void) {
    boot();
    type_text("COLOR 2,14\n");
    frames(10);
    int col_ok = gal_color_mode() == 1 && gal_attrs()[0] == 0x2E &&
                 gal_attrs()[511] == 0x2E && gal_attrs2()[0] == 0xEE &&
                 gal_attrs3()[0] == 0x0E && !screen_has("WHAT?");
    check(col_ok, "romc: BASIC COLOR bg,fg fills attribute planes");
    if (!col_ok) dump_screen();

    type_text("COLOR 0,15\nPLOT 1,1,1\n");
    frames(10);
    int plot_ok = gal_screen()[0] == 0x88 && !screen_has("WHAT?");
    check(plot_ok, "romc: BASIC PLOT sets a block pixel");
    if (!plot_ok) dump_screen();
    type_text("PLOT 1,1,0\n");
    frames(10);
    check(gal_screen()[0] == 0x80 && !screen_has("WHAT?"),
          "romc: BASIC PLOT clears a block pixel");

    type_text("LINE 0,45,7,45\n");
    frames(10);
    int line_ok = gal_screen()[15 * 32 + 0] == 0x83 &&
                  gal_screen()[15 * 32 + 1] == 0x83 &&
                  gal_screen()[15 * 32 + 2] == 0x83 &&
                  gal_screen()[15 * 32 + 3] == 0x83 && !screen_has("WHAT?");
    check(line_ok, "romc: BASIC LINE draws horizontal blocks");
    if (!line_ok) dump_screen();

    type_text("CIRCLE 50,40,5\n");
    frames(10);
    int circ_ok = gal_screen()[11 * 32 + 25] == 0xB0 &&
                  gal_screen()[15 * 32 + 25] == 0x83 &&
                  gal_screen()[13 * 32 + 22] == 0xAA &&
                  gal_screen()[13 * 32 + 27] == 0xAA && !screen_has("WHAT?");
    check(circ_ok, "romc: BASIC CIRCLE draws block ring");
    if (!circ_ok) dump_screen();

    type_text("COLOR 20,0\n");
    frames(10);
    check(screen_has("WHAT?"), "romc: BASIC COLOR rejects out-of-range colour");

    boot();
    type_text("10 COLOR 1,14\n20 PLOT 0,0,1\n30 LINE 0,45,63,45\n"
              "40 CIRCLE 32,24,5\n50 PRINT \"OK\"\nRUN\n");
    frames(40);
    int seq_ok = screen_has("OK") && !screen_has("WHAT?") &&
          (gal_screen()[0] & 0x80) && gal_screen()[15 * 32] == 0x83;
    check(seq_ok, "romc: program runs several ROM C commands in sequence");
    if (!seq_ok) dump_screen();
}

static void test_basic_bitmap(void) {
    boot();
    type_text("HIRES 1\n");
    frames(10);
    check(gal_color_mode() == 0x09 && !screen_has("WHAT?"),
          "romc: BASIC HIRES 1 enables colour bitmap mode");
    type_text("PIXEL 0,0,1\nPIXEL 255,207,1\nPIXEL 1,0,1\nPIXEL 0,0,0\n");
    frames(20);
    check(!screen_has("WHAT?") && gal_bitmap()[0] == 0x40 &&
          gal_bitmap()[GAL_BITMAP_SIZE - 1] == 0x01,
          "romc: BASIC PIXEL set/clear bit layout");
    type_text("COLOR 2,14\n");
    frames(10);
    check(gal_color_mode() == 0x09 && gal_attrs()[0] == 0x2E &&
          gal_attrs2()[0] == 0xEE && gal_attrs3()[0] == 0x0E &&
          !screen_has("WHAT?"),
          "romc: BASIC COLOR preserves bitmap mode bit 3");
    type_text("PLOT 7,5,1\n");
    frames(10);
    check(!screen_has("WHAT?") && gal_bitmap()[5 * 32] == 0x01,
          "romc: BASIC PLOT in bitmap mode sets hi-res pixel");
    type_text("LINE 0,10,15,10\n");
    frames(10);
    check(!screen_has("WHAT?") && gal_bitmap()[10 * 32] == 0xFF &&
          gal_bitmap()[10 * 32 + 1] == 0xFF,
          "romc: BASIC LINE in bitmap mode draws hi-res pixels");
    type_text("CIRCLE 50,50,10\n");
    frames(10);
    check(!screen_has("WHAT?") &&
          (gal_bitmap()[50 * 32 + (60 >> 3)] & (0x80 >> (60 & 7))) != 0,
          "romc: BASIC CIRCLE in bitmap mode draws hi-res pixels");
    type_text("CIRCLE 2,2,10\n");
    frames(10);
    check(!screen_has("WHAT?") &&
          (gal_bitmap()[2 * 32 + (246 >> 3)] & (0x80 >> (246 & 7))) == 0,
          "romc: BASIC CIRCLE in bitmap mode clips off-screen pixels");
    type_text("HIRES 0\n");
    frames(10);
    check(gal_color_mode() == 1 && !screen_has("WHAT?"),
          "romc: BASIC HIRES 0 returns to text mode");
    boot();
    type_text("HIRES 2\n");
    frames(10);
    check(screen_has("WHAT?"), "romc: BASIC HIRES rejects invalid argument");
    boot();
    type_text("PIXEL 256,0,1\n");
    frames(10);
    check(screen_has("WHAT?"), "romc: BASIC PIXEL rejects x > 255");
    boot();
    type_text("PIXEL 0,208,1\n");
    frames(10);
    check(screen_has("WHAT?"), "romc: BASIC PIXEL rejects y > 207");
    boot();
    type_text("PIXEL 0,0,2\n");
    frames(10);
    check(screen_has("WHAT?"), "romc: BASIC PIXEL rejects c > 1");
    boot();
    type_text("HIRES 1\nLINE 0,0,255,207\n");
    frames(20);
    check(!screen_has("WHAT?") &&
          (gal_bitmap()[0] & 0x80) &&
          (gal_bitmap()[207 * 32 + 31] & 0x01) &&
          (gal_bitmap()[104 * 32 + (128 >> 3)] & (0x80 >> (128 & 7))) &&
          (gal_bitmap()[51 * 32 + (64 >> 3)] & (0x80 >> (64 & 7))) == 0,
          "romc: BASIC hi-res LINE draws full-screen diagonal");
}

static void test_disk(void) {
    gal_disk_format();
    boot();
    load_code(CONF_DISK_ADDR, conf_disk, sizeof(conf_disk));
    type_text("A=USR(13312)\n");             // 13312 = 0x3400
    frames(20);
    check(gal_color_mode() == 7, "disk: R9 ports 0x84-0x88 conformance");
    if (gal_color_mode() != 7) {
        printf("  color_mode=%d (expected 7)\n", gal_color_mode());
        dump_screen();
    }

    gal_disk_format();
    boot();
    type_text("10 PRINT 42\n");
    frames(10);
    type_text("DSAVE \"TEST\"\n");
    frames(20);
    check(!screen_has("WHAT?"), "disk: BASIC DSAVE saves program cleanly");
    if (screen_has("WHAT?")) dump_screen();

    type_text("NEW\n");
    frames(10);
    type_text("DIR\n");
    frames(20);
    check(screen_has("TEST") && !screen_has("WHAT?"), "disk: BASIC DIR lists saved file");
    if (!screen_has("TEST")) dump_screen();

    // Verify persistence across a CPU hard reset.
    boot();
    type_text("DLOAD \"TEST\"\n");
    frames(20);
    check(!screen_has("WHAT?"), "disk: BASIC DLOAD survives reset");
    if (screen_has("WHAT?")) dump_screen();
    type_text("RUN\n");
    frames(20);
    check(screen_has("42") && !screen_has("WHAT?"), "disk: DLOAD program runs and prints 42");
    if (!screen_has("42")) dump_screen();

    // Overwrite existing file cleanly.
    type_text("10 PRINT 99\n");
    frames(10);
    type_text("DSAVE \"test\"\n");
    frames(20);
    check(!screen_has("WHAT?"), "disk: BASIC DSAVE overwrites case-insensitively");
    type_text("NEW\n");
    frames(10);
    type_text("DLOAD \"TEST\"\n");
    frames(20);
    type_text("RUN\n");
    frames(20);
    check(screen_has("99") && !screen_has("WHAT?"), "disk: overwritten program prints 99");
    if (!screen_has("99")) dump_screen();

    // Erase and confirm DLOAD rejects missing file.
    type_text("ERASE \"TEST\"\n");
    frames(20);
    check(!screen_has("WHAT?"), "disk: BASIC ERASE deletes file");
    type_text("DLOAD \"TEST\"\n");
    frames(20);
    check(screen_has("WHAT?"), "disk: DLOAD missing file prints WHAT?");

    // Reject empty / overlong names.
    boot();
    type_text("DSAVE \"\"\n");
    frames(10);
    check(screen_has("WHAT?"), "disk: DSAVE rejects empty filename");
    boot();
    type_text("DSAVE \"TOOLONGNAME\"\n");
    frames(10);
    check(screen_has("WHAT?"), "disk: DSAVE rejects >8 char filename");
}

int main(int argc, char **argv) {
    if (argc > 2 && strcmp(argv[1], "--parse") == 0) {
        int ok = 0;
        for (int i = 2; i < argc; i++) {
            gal_reset();
            if (load_gtp(argv[i])) {
                ok++;
            } else {
                printf("FAIL parse %s\n", argv[i]);
                failures++;
            }
        }
        printf("GTP parse: %d/%d files ok\n", ok, argc - 2);
        return failures ? 1 : 0;
    }
    if (argc > 2 && strcmp(argv[1], "--emit") == 0) {
        char path[512];
        emit_all(argv[2]);
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_colour.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_colour.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_sound.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_sound.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_romc.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_romc.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_gfx.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_gfx.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_disk.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_disk.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_bitmap.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_bitmap.gtp parses back");
        return failures ? 1 : 0;
    }
    printf("Galaksija 2.0 host tests\n");
    test_boot();
    test_video_init();
    test_basic();
    test_loader();
    test_classic();
    test_flappy();
    test_jetpack();
    test_colour();
    test_sound();
    test_romc();
    test_gfx_romc();
    test_bitmap();
    test_bitmap_demo();
    test_basic_romc();
    test_basic_gfx();
    test_basic_bitmap();
    test_disk();
    printf("%s (%d failure%s)\n", failures ? "FAILED" : "PASSED", failures,
           failures == 1 ? "" : "s");
    return failures ? 1 : 0;
}
