// Galaksija 2.0 on RP2040: emulator core on core 1, USB CDC link on core 0.
// The browser Web Serial client draws the 256x208 screen and sends key events.
#include <string.h>

#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "hardware/clocks.h"
#include "tusb.h"

#include "emu.h"
#include "ay.h"
#include "bootanim.h"
#include "led.h"

#define PROTO_SYNC0   0xA5
#define PROTO_SYNC1   0x5A
#define CMD_KEY       0x01
#define CMD_RESET     0x02
#define CMD_COLOR_DEMO 0x03
#define CMD_WRITE_MEM 0x04   // [addr_lo, addr_hi, data...] up to 128 bytes
#define CMD_WARM_START 0x05 // jump to BASIC warm start after loading
#define RSP_SCREEN    0x81   // legacy mono-only frame (unused by new client)
#define RSP_VIDEO     0x82   // 512 chars + 3x512 attrs + 1 flags byte
#define RSP_ACK       0x83   // 1 byte status (0 = ok)
#define RSP_AUDIO     0x84   // signed 16-bit LE mono PCM, 22050 Hz
#define AUDIO_RATE    22050u
#define AUDIO_FRAME_SAMPLES (AUDIO_RATE / 50u)   // 441 samples per 50 Hz frame
#define AUDIO_RING_SIZE 8192u
#define AUDIO_RING_MASK (AUDIO_RING_SIZE - 1u)
#define SCREEN_SIZE   512
#define VIDEO_SIZE    (SCREEN_SIZE * 4 + 1)   // flags: bit0 colour, bit1 3-band, bit2 right-half

#define FRAME_US      20000

static uint8_t video_mailbox[VIDEO_SIZE];
static uint8_t video_ref[VIDEO_SIZE];
static volatile bool video_sending;
static volatile bool video_force;
static volatile bool reset_requested;
static volatile bool color_demo_requested;
static volatile bool mem_write_pending;
static volatile uint16_t mem_write_addr;
static volatile uint8_t mem_write_len;
static uint8_t mem_write_data[128];
static volatile bool warm_start_requested;
static volatile bool ack_pending;
static volatile bool host_connected;
static volatile uint64_t loading_until_us;

static int16_t audio_ring[AUDIO_RING_SIZE];
static int16_t audio_frame[AUDIO_FRAME_SAMPLES];
static uint8_t audio_tx_buf[AUDIO_FRAME_SAMPLES * 2];
static volatile uint32_t audio_head;   // written by core1 (producer)
static volatile uint32_t audio_tail;   // written by core0 (consumer)

static void audio_push(const int16_t *samples, uint32_t n) {
    uint32_t h = audio_head, t = audio_tail;
    if (h - t > AUDIO_RING_SIZE - n) return;   // drop frame if host is too slow
    for (uint32_t i = 0; i < n; i++) audio_ring[(h + i) & AUDIO_RING_MASK] = samples[i];
    __dmb();
    audio_head = h + n;
}

// Minimum key hold: a fast browser tap can send down+up within one 20 ms
// emulator frame, so the emulated Z80/game never sees it. Hold every press
// for at least ~3 frames before releasing.
#define KEY_MIN_HOLD_US 60000ull
static uint64_t key_down_at[GAL_KEY_COUNT];
static uint64_t key_release_at[GAL_KEY_COUNT];

static void keys_clear(void) {
    for (int i = 0; i < GAL_KEY_COUNT; i++) {
        gal_keys[i] = 0;
        key_release_at[i] = 0;
    }
}

static void key_event(uint8_t code, bool down) {
    if (code == 0 || code >= GAL_KEY_COUNT) return;
    uint64_t now = time_us_64();
    if (down) {
        gal_keys[code] = 1;
        key_down_at[code] = now;
        key_release_at[code] = 0;
    } else {
        uint64_t min_release = key_down_at[code] + KEY_MIN_HOLD_US;
        if (now >= min_release) {
            gal_keys[code] = 0;
            key_release_at[code] = 0;
        } else {
            key_release_at[code] = min_release;
        }
    }
}

static void key_service(void) {
    uint64_t now = time_us_64();
    for (int i = 0; i < GAL_KEY_COUNT; i++) {
        if (key_release_at[i] && now >= key_release_at[i]) {
            gal_keys[i] = 0;
            key_release_at[i] = 0;
        }
    }
}

static void build_video(uint8_t *out) {
    memcpy(out, gal_screen(), SCREEN_SIZE);
    memcpy(out + SCREEN_SIZE, gal_attrs(), SCREEN_SIZE);
    memcpy(out + SCREEN_SIZE * 2, gal_attrs2(), SCREEN_SIZE);
    memcpy(out + SCREEN_SIZE * 3, gal_attrs3(), SCREEN_SIZE);
    out[SCREEN_SIZE * 4] = (uint8_t)(gal_color_mode() & 7);

    // Rainbow tint for the original ROM's "@'READY" prompt (row 0, cols 0-6).
    // Presentation equivalent of 2.0 boot code preloading those attribute
    // bytes before handing off to ROM A; disappears once the text changes.
    static const uint8_t ready_rainbow[7] = { 2, 6, 14, 4, 5, 1, 3 };
    if (memcmp(out, "@'READY", 7) == 0 && (out[SCREEN_SIZE * 4] & 1)) {
        uint8_t *attr = out + SCREEN_SIZE;
        for (int i = 0; i < 7; i++) {
            attr[i] = (uint8_t)((attr[i] & 0xF0) | ready_rainbow[i]);
        }
    }
}

enum { BOOT_WAIT_HOST, BOOT_ANIM, BOOT_RUN };
static volatile int boot_state = BOOT_WAIT_HOST;

static void core1_main(void) {
    gal_reset();
    bool ref_valid = false;
    int anim_frame = 0;
    uint64_t next_us = time_us_64() + FRAME_US;

    for (;;) {
        if (reset_requested) {
            reset_requested = false;
            if (host_connected) {
                boot_state = BOOT_ANIM;      // replay the 1986-style boot animation
                anim_frame = 0;
                ref_valid = false;
            } else {
                gal_reset();
                ref_valid = false;
            }
        }
        if (color_demo_requested) {
            color_demo_requested = false;
            gal_color_demo_toggle();
        }
        if (mem_write_pending) {
            for (uint8_t i = 0; i < mem_write_len; i++) {
                gal_mem_write((uint16_t)(mem_write_addr + i), mem_write_data[i]);
            }
            mem_write_pending = false;
            __dmb();
            ack_pending = true;
        }
        if (warm_start_requested) {
            warm_start_requested = false;
            if (boot_state == BOOT_RUN) gal_warm_start();
            __dmb();
            ack_pending = true;
        }
        if (video_force) {
            video_force = false;
            ref_valid = false;
        }

        if (boot_state == BOOT_WAIT_HOST) {
            if (host_connected) {
                boot_state = BOOT_ANIM;
                anim_frame = 0;
                ref_valid = false;
            }
        } else if (boot_state == BOOT_ANIM) {
            if (!host_connected) {
                anim_frame = 0;
            } else {
                if (!video_sending) {
                    bootanim_render(anim_frame, video_mailbox,
                                    video_mailbox + SCREEN_SIZE);
                    memset(video_mailbox + SCREEN_SIZE * 2, 0xFF, SCREEN_SIZE);
                    memset(video_mailbox + SCREEN_SIZE * 3, 0x0F, SCREEN_SIZE);
                    video_mailbox[SCREEN_SIZE * 4] = 1;   // colour view, 1-band
                    if (!ref_valid || memcmp(video_ref, video_mailbox, VIDEO_SIZE) != 0) {
                        memcpy(video_ref, video_mailbox, VIDEO_SIZE);
                        ref_valid = true;
                        __dmb();
                        video_sending = true;
                    }
                }
                anim_frame++;
                if (anim_frame >= BOOTANIM_FRAMES) {
                    gal_reset();
                    boot_state = BOOT_RUN;
                    ref_valid = false;
                }
            }
        } else {
            gal_run_frame();
            ay_render(audio_frame, AUDIO_FRAME_SAMPLES);
            audio_push(audio_frame, AUDIO_FRAME_SAMPLES);
            if (!video_sending) {
                build_video(video_mailbox);
                if (!ref_valid || memcmp(video_ref, video_mailbox, VIDEO_SIZE) != 0) {
                    memcpy(video_ref, video_mailbox, VIDEO_SIZE);
                    ref_valid = true;
                    __dmb();
                    video_sending = true;
                }
            }
        }

        next_us += FRAME_US;
        uint64_t now = time_us_64();
        if (next_us > now) {
            sleep_us(next_us - now);
        } else if (now - next_us > 200000) {
            next_us = now;   // emulator fell behind; resync pacing
        }
    }
}

// --- USB CDC protocol (A5 5A | type | len_lo len_hi | payload | checksum) ---

static void send_frame(uint8_t type, const uint8_t *data, uint16_t len) {
    uint8_t hdr[5] = { PROTO_SYNC0, PROTO_SYNC1, type, (uint8_t)len, (uint8_t)(len >> 8) };
    uint8_t sum = 0;
    for (int i = 2; i < 5; i++) sum += hdr[i];
    for (uint16_t i = 0; i < len; i++) sum += data[i];
    tud_cdc_write(hdr, 5);
    if (len) tud_cdc_write(data, len);
    tud_cdc_write(&sum, 1);
    tud_cdc_write_flush();
}

static void handle_frame(uint8_t type, const uint8_t *payload, uint16_t len) {
    if (type == CMD_KEY && len == 2) {
        key_event(payload[0], payload[1] != 0);
    } else if (type == CMD_RESET && len == 0) {
        reset_requested = true;
        keys_clear();
    } else if (type == CMD_COLOR_DEMO && len == 0) {
        color_demo_requested = true;
    } else if (type == CMD_WRITE_MEM && len >= 2 && len <= sizeof(mem_write_data) + 2) {
        mem_write_addr = (uint16_t)(payload[0] | ((uint16_t)payload[1] << 8));
        mem_write_len = (uint8_t)(len - 2);
        memcpy(mem_write_data, payload + 2, mem_write_len);
        mem_write_pending = true;
        loading_until_us = time_us_64() + 500000;
    } else if (type == CMD_WARM_START && len == 0) {
        warm_start_requested = true;
        loading_until_us = time_us_64() + 500000;
    }
}

static uint8_t rx_type, rx_payload[130], rx_len, rx_pos, rx_sum;
static uint16_t rx_len_full;
static uint8_t rx_state;

static void rx_byte(uint8_t b) {
    switch (rx_state) {
    case 0: if (b == PROTO_SYNC0) rx_state = 1; break;
    case 1: rx_state = (b == PROTO_SYNC1) ? 2 : (b == PROTO_SYNC0 ? 1 : 0); break;
    case 2: rx_type = b; rx_sum = b; rx_state = 3; break;
    case 3: rx_len_full = b; rx_sum += b; rx_state = 4; break;
    case 4:
        rx_len_full |= (uint16_t)b << 8;
        rx_sum += b;
        if (rx_len_full > sizeof(rx_payload)) { rx_state = 0; break; }
        rx_len = (uint8_t)rx_len_full;
        rx_pos = 0;
        rx_state = rx_len ? 5 : 6;
        break;
    case 5:
        rx_payload[rx_pos++] = b;
        rx_sum += b;
        if (rx_pos >= rx_len) rx_state = 6;
        break;
    case 6:
        if (b == rx_sum) handle_frame(rx_type, rx_payload, rx_len);
        rx_state = 0;
        break;
    }
}

int main(void) {
    set_sys_clock_khz(133000, true);

    led_init();                 // onboard WS2812 (GP16) status LED
    tud_init(0);
    multicore_launch_core1(core1_main);

    bool was_connected = false;
    for (;;) {
        tud_task();

        bool connected = tud_cdc_connected();
        if (connected && !was_connected) {
            video_force = true;
            audio_tail = audio_head;   // drop stale audio before the link starts
        }
        was_connected = connected;
        host_connected = connected;

        led_mode_t lm;
        uint64_t now_us = time_us_64();
        if (!host_connected) {
            lm = LED_WAIT;                    // blue breathing: waiting for web app
        } else if (now_us < loading_until_us) {
            lm = LED_LOADING;                 // yellow blink: .GTP loading
        } else if (boot_state == BOOT_WAIT_HOST || boot_state == BOOT_ANIM) {
            lm = LED_BOOT;                    // rainbow: boot animation
        } else {
            lm = LED_RUN;                     // green: emulator ready/running
        }
        led_set_mode(lm);
        led_task();

        if (connected) {
            uint32_t avail = tud_cdc_available();
            while (avail) {
                uint8_t buf[64];
                uint32_t n = avail > sizeof(buf) ? sizeof(buf) : avail;
                n = tud_cdc_read(buf, n);
                for (uint32_t i = 0; i < n; i++) rx_byte(buf[i]);
                avail = tud_cdc_available();
            }
        } else {
            rx_state = 0;
            video_sending = false;
            keys_clear();   // never leave a key stuck when the host disappears
            audio_tail = audio_head;
        }

        key_service();

        if (ack_pending) {
            __dmb();
            if (connected && tud_cdc_write_available() >= 10) {
                uint8_t status = 0;
                send_frame(RSP_ACK, &status, 1);
                __dmb();
                ack_pending = false;
            }
        }

        if (video_sending) {
            __dmb();
            if (connected && tud_cdc_write_available() >= VIDEO_SIZE + 6) {
                send_frame(RSP_VIDEO, video_mailbox, VIDEO_SIZE);
                __dmb();
                video_sending = false;
            }
        }

        if (connected) {
            uint32_t avail = audio_head - audio_tail;
            if (avail) {
                uint32_t n = avail > AUDIO_FRAME_SAMPLES ? AUDIO_FRAME_SAMPLES : avail;
                uint32_t bytes = n * 2u;
                if (tud_cdc_write_available() >= bytes + 6u) {
                    for (uint32_t i = 0; i < n; i++) {
                        int16_t s = audio_ring[(audio_tail + i) & AUDIO_RING_MASK];
                        audio_tx_buf[2 * i] = (uint8_t)((uint16_t)s & 0xFF);
                        audio_tx_buf[2 * i + 1] = (uint8_t)((uint16_t)s >> 8);
                    }
                    send_frame(RSP_AUDIO, audio_tx_buf, (uint16_t)bytes);
                    audio_tail += n;
                }
            }
        }
    }
}
