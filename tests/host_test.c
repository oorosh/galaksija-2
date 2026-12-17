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
}

int main(int argc, char **argv) {
    if (argc > 2 && strcmp(argv[1], "--emit") == 0) {
        char path[512];
        emit_all(argv[2]);
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_colour.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_colour.gtp parses back");
        gal_reset();
        snprintf(path, sizeof(path), "%s/conf_sound.gtp", argv[2]);
        check(load_gtp(path), "emit: conf_sound.gtp parses back");
        return failures ? 1 : 0;
    }
    printf("Galaksija 2.0 host tests\n");
    test_boot();
    test_basic();
    test_loader();
    test_classic();
    test_colour();
    test_sound();
    printf("%s (%d failure%s)\n", failures ? "FAILED" : "PASSED", failures,
           failures == 1 ? "" : "s");
    return failures ? 1 : 0;
}
