#include "led.h"

#include "pico/stdlib.h"
#include "hardware/pio.h"
#include "hardware/clocks.h"
#include "ws2812.pio.h"

#define LED_PIN       16
#define LED_MAX       3         // 0..255 brightness ceiling for a single pixel (~1%)
#define STEP_US       20000     // 50 Hz animation tick
#define HUE_STEP      4         // of 768 per tick (~3.8 s rainbow rotation)
#define LED_FREQ      800000.f

static PIO led_pio = pio1;
static uint led_sm;
static led_mode_t mode = LED_WAIT;
static uint16_t hue;
static uint64_t next_us;
static uint64_t mode_started_us;

static void put_rgb(uint8_t r, uint8_t g, uint8_t b) {
    // WS2812 wire order is GRB; MSB-first layout from pico-examples.
    uint32_t grb = ((uint32_t)r << 8) | ((uint32_t)g << 16) | (uint32_t)b;
    pio_sm_put_blocking(led_pio, led_sm, grb << 8u);
}

static void wheel(uint16_t pos, uint8_t *r, uint8_t *g, uint8_t *b) {
    pos %= 768;
    if (pos < 256) {
        *r = (uint8_t)(255 - pos);
        *g = (uint8_t)pos;
        *b = 0;
    } else if (pos < 512) {
        *r = 0;
        *g = (uint8_t)(511 - pos);
        *b = (uint8_t)(pos - 256);
    } else {
        *r = (uint8_t)(pos - 512);
        *g = 0;
        *b = (uint8_t)(767 - pos);
    }
}

void led_init(void) {
    led_sm = pio_claim_unused_sm(led_pio, true);
    uint offset = pio_add_program(led_pio, &ws2812_program);
    ws2812_program_init(led_pio, led_sm, offset, LED_PIN, LED_FREQ, false);
    mode = LED_WAIT;
    hue = 0;
    next_us = time_us_64();
    mode_started_us = next_us;
}

void led_set_mode(led_mode_t m) {
    if (m == mode) return;
    mode = m;
    mode_started_us = time_us_64();
    if (m == LED_BOOT) hue = 0;
}

static uint8_t scale(uint8_t channel, uint8_t level) {
    return (uint8_t)(((uint16_t)channel * level) / 255);
}

void led_task(void) {
    uint64_t now = time_us_64();
    if (now < next_us) return;
    next_us = now + STEP_US;

    uint64_t elapsed_ms = (now - mode_started_us) / 1000;

    switch (mode) {
    case LED_WAIT: {
        // Slow blue breathing (2.4 s period): waiting for the TV/web link.
        uint32_t p = (uint32_t)(elapsed_ms % 2400);
        uint32_t tri = p < 1200 ? p : 2400 - p;
        uint8_t level = (uint8_t)(1 + (tri * (LED_MAX - 1)) / 1200);
        put_rgb(scale(0x5B, level), scale(0x8C, level), scale(0xFF, level));
        break;
    }
    case LED_BOOT: {
        // Rainbow during the 1986-style boot animation.
        uint8_t r, g, b;
        wheel(hue, &r, &g, &b);
        put_rgb(scale(r, LED_MAX), scale(g, LED_MAX), scale(b, LED_MAX));
        hue = (uint16_t)((hue + HUE_STEP) % 768);
        break;
    }
    case LED_RUN: {
        // Calm solid mint green: emulator running / ready.
        put_rgb(scale(0x5F, LED_MAX), scale(0xD9, LED_MAX), scale(0x8A, LED_MAX));
        break;
    }
    case LED_LOADING: {
        // Yellow blink (250 ms on / 250 ms off) while loading a .GTP file.
        if ((elapsed_ms / 250) & 1) {
            put_rgb(0, 0, 0);
        } else {
            put_rgb(scale(0xFF, LED_MAX), scale(0xD1, LED_MAX), scale(0x66, LED_MAX));
        }
        break;
    }
    }
}
