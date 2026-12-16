#include "bootanim.h"

#include <string.h>

#define COLS 32
#define ROWS 16
#define CELLS (COLS * ROWS)

// Palette indices from the "Jadran 16" palette.
enum {
    C_VOID = 0, C_BLUE = 1, C_RED = 2, C_MAG = 3, C_GREEN = 4, C_CYAN = 5,
    C_OCHRE = 6, C_PARCH = 7, C_SLATE = 8, C_SKY = 9, C_CORAL = 10,
    C_ORCHID = 11, C_MINT = 12, C_BCYAN = 13, C_SUN = 14, C_PAPER = 15
};

static const int16_t cos_lut[64] = {
    256, 255, 251, 245, 237, 226, 213, 198, 181, 162, 142, 121, 98, 74, 50, 25,
    0, -25, -50, -74, -98, -121, -142, -162, -181, -198, -213, -226, -237, -245, -251, -255,
    -256, -255, -251, -245, -237, -226, -213, -198, -181, -162, -142, -121, -98, -74, -50, -25,
    0, 25, 50, 74, 98, 121, 142, 162, 181, 198, 213, 226, 237, 245, 251, 255
};

static uint8_t bmask[CELLS];
static uint8_t bfg[CELLS];

static int16_t stars_x[56], stars_y[56];
static uint8_t stars_c[56];
static uint8_t anim_init_done;

static void anim_init(void) {
    uint16_t seed = 0x1986;
    static const uint8_t scol[6] = { C_PAPER, C_BCYAN, C_SKY, C_SUN, C_ORCHID, C_MINT };
    for (int i = 0; i < 56; i++) {
        seed = (uint16_t)(seed * 25173u + 13849u);
        stars_x[i] = (int16_t)((seed >> 3) % 64);
        seed = (uint16_t)(seed * 25173u + 13849u);
        stars_y[i] = (int16_t)((seed >> 3) % 48);
        stars_c[i] = scol[i % 6];
    }
    anim_init_done = 1;
}

static void put_char(uint8_t *screen, uint8_t *attrs, int x, int y, uint8_t ch, uint8_t fg) {
    if ((unsigned)x >= COLS || (unsigned)y >= ROWS) return;
    int i = y * COLS + x;
    screen[i] = ch;
    attrs[i] = fg;   // background 0 (void)
}

static void put_blockchar(uint8_t *screen, uint8_t *attrs, int x, int y, uint8_t mask, uint8_t fg) {
    put_char(screen, attrs, x, y, (uint8_t)(0x80 | (mask & 0x3F)), fg);
}

static void plot_block(int bx, int by, uint8_t color) {
    if ((unsigned)bx >= 64 || (unsigned)by >= 48) return;
    int cell = (by / 3) * COLS + (bx / 2);
    int bit = (by % 3) * 2 + (bx & 1);
    bmask[cell] |= (uint8_t)(1u << bit);
    bfg[cell] = color;
}

static void clear_panel(uint8_t *screen, uint8_t *attrs, int x0, int y0, int x1, int y1) {
    for (int y = y0; y <= y1; y++) {
        for (int x = x0; x <= x1; x++) {
            int i = y * COLS + x;
            bmask[i] = 0;
            bfg[i] = 0;
            screen[i] = 0x20;
            attrs[i] = 0;
        }
    }
}

void bootanim_render(int frame, uint8_t *screen, uint8_t *attrs) {
    if (!anim_init_done) anim_init();

    memset(bmask, 0, sizeof(bmask));
    memset(bfg, 0, sizeof(bfg));
    memset(screen, ' ', CELLS);
    memset(attrs, C_VOID, CELLS);

    // Starfield (twinkles gently).
    for (int i = 0; i < 56; i++) {
        if ((((frame >> 2) + i * 7) % 11) < 8) {
            plot_block(stars_x[i], stars_y[i], stars_c[i]);
        }
    }

    // Rotating spiral galaxy expanding from the centre.
    if (frame >= 4 && frame <= 150) {
        int prog = frame <= 12 ? 0 : (frame - 12);
        if (prog > 100) prog = 100;           // fully expanded by frame 112
        int maxr = 2 + (prog * 30) / 100;
        int phase = frame / 2;
        static const uint8_t armcol[6] = { C_BCYAN, C_SKY, C_ORCHID, C_MINT, C_SUN, C_PAPER };
        for (int arm = 0; arm < 3; arm++) {
            for (int t = 0; t < 80; t++) {
                int rad = (t * maxr) / 79;
                int ang = (t * 2 + arm * 21 + phase) & 63;
                int cx = cos_lut[ang];
                int sy = cos_lut[(ang + 48) & 63];
                int x = 32 + (cx * rad) / 256;
                int y = 24 + (sy * rad * 3) / (256 * 5);
                uint8_t color = armcol[(t / 8 + arm + (frame >> 3)) % 6];
                plot_block(x, y, color);
            }
        }
        // Bright galactic core.
        uint8_t core = (frame & 8) ? C_PAPER : C_SUN;
        plot_block(31, 23, core); plot_block(32, 24, core);
        plot_block(32, 23, C_BCYAN); plot_block(31, 24, C_BCYAN);
    }

    // Early sparkle.
    if (frame < 12) {
        plot_block(31, 23, C_PAPER);
        plot_block(32, 24, C_PAPER);
        if (frame >= 4) { plot_block(31, 22, C_SUN); plot_block(33, 24, C_SUN); }
        if (frame >= 8) { plot_block(30, 23, C_BCYAN); plot_block(32, 25, C_BCYAN); }
    }

    // Convert block masks to Galaksija block-graphics character cells.
    for (int i = 0; i < CELLS; i++) {
        if (bmask[i]) {
            screen[i] = (uint8_t)(0x80 | bmask[i]);
            attrs[i] = bfg[i];
        }
    }

    // Logo / credits phase.
    if (frame >= 75) {
        clear_panel(screen, attrs, 5, 2, 26, 14);

        static const uint8_t logo[] = "GALAKSIJA II";
        static const uint8_t sub[] = { 'R','A',0x5B,'U','N','A','R',' ','U',' ','V','A',0x5E,'O','J',' ','K','U',0x5C,'I' };
        static const uint8_t year[] = "1986";
        static const uint8_t load[] = "LOADING BASIC";
        static const uint8_t ok[] = "16K OK";

        int shown = frame - 75;
        if (shown > 12) shown = 12;
        for (int i = 0; i < shown; i++) {
            static const uint8_t cols[6] = { C_PAPER, C_SUN, C_BCYAN, C_MINT, C_ORCHID, C_SKY };
            uint8_t col = cols[((frame >> 2) + i) % 6];
            put_char(screen, attrs, 10 + i, 2, logo[i], col);
            if (frame >= 88) {
                uint8_t ucol = cols[((frame >> 2) + i + 2) % 6];
                put_blockchar(screen, attrs, 10 + i, 3, 0x03, ucol);
            }
        }

        if (frame >= 95) {
            int sn = frame - 95;
            if (sn > 20) sn = 20;
            for (int i = 0; i < sn; i++) put_char(screen, attrs, 6 + i, 5, sub[i], C_PAPER);
        }

        if (frame >= 120) {
            for (int i = 0; i < 4; i++) put_char(screen, attrs, 14 + i, 7, year[i], C_SUN);
        }

        if (frame >= 122) {
            for (int i = 0; i < 13; i++) put_char(screen, attrs, 9 + i, 10, load[i], C_BCYAN);
            int dots = ((frame - 122) / 5) % 4;
            for (int i = 0; i < dots; i++) put_char(screen, attrs, 22 + i, 10, '.', C_BCYAN);
        }

        if (frame >= 125) {
            int filled = ((frame - 125) * 16) / 60;
            if (filled > 16) filled = 16;
            for (int i = 0; i < 16; i++) {
                uint8_t col = i < filled ? (i < 8 ? C_BCYAN : C_MINT) : C_SLATE;
                put_blockchar(screen, attrs, 8 + i, 12, 0x3F, col);
            }
        }

        if (frame >= 185) {
            for (int i = 0; i < 6; i++) put_char(screen, attrs, 13 + i, 14, ok[i], C_MINT);
        }
    }
}
