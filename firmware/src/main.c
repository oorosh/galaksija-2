// Galaksija 2.0 on RP2040: emulator core on core 1, USB CDC link on core 0.
// The browser Web Serial client draws the 256x208 screen and sends key events.
#include <string.h>

#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "pico/flash.h"
#include "pico/platform.h"
#include "hardware/clocks.h"
#include "hardware/flash.h"
#include "hardware/regs/addressmap.h"
#include "hardware/sync.h"
#include "tusb.h"

#include "emu.h"
#include "ay.h"
#include "led.h"

#define PROTO_SYNC0   0xA5
#define PROTO_SYNC1   0x5A
#define CMD_KEY       0x01
#define CMD_RESET     0x02
#define CMD_WRITE_MEM 0x04   // [addr_lo, addr_hi, data...] up to 1024 bytes
#define CMD_WARM_START 0x05 // jump to BASIC warm start after loading
#define RSP_SCREEN    0x81   // legacy mono-only frame (unused by new client)
#define RSP_VIDEO     0x82   // 512 chars + 3x512 attrs + 1 flags byte
#define RSP_ACK       0x83   // 1 byte status (0 = ok)
#define RSP_AUDIO     0x84   // signed 16-bit LE mono PCM, 22050 Hz
#define RSP_BITMAP    0x85   // 6656-byte hi-res bitmap RAM
#define AUDIO_RATE    22050u
#define AUDIO_FRAME_SAMPLES (AUDIO_RATE / 50u)   // 441 samples per 50 Hz frame
#define AUDIO_RING_SIZE 8192u
#define AUDIO_RING_MASK (AUDIO_RING_SIZE - 1u)
#define SCREEN_SIZE   512
#define VIDEO_SIZE    (SCREEN_SIZE * 4 + 1)   // flags: bit0 colour, bit1 3-band, bit2 right-half, bit3 bitmap
#define BITMAP_SIZE   GAL_BITMAP_SIZE
#define MEM_WRITE_MAX 1024

#define FRAME_US      20000

// Persistent disk lives in the last 64 KB of the Pico's flash.
#define FLASH_DISK_OFFSET (PICO_FLASH_SIZE_BYTES - GAL_DISK_SIZE)

static uint8_t video_mailbox[VIDEO_SIZE];
static uint8_t bitmap_mailbox[BITMAP_SIZE];
static volatile bool video_sending;
static volatile bool bitmap_sending;
static volatile bool video_force;
static volatile bool reset_requested;
static volatile bool mem_write_pending;
static volatile uint16_t mem_write_addr;
static volatile uint16_t mem_write_len;
static uint8_t mem_write_data[MEM_WRITE_MAX];
static volatile bool warm_start_requested;
static volatile bool ack_pending;
static volatile bool disk_commit_requested;
static volatile bool disk_commit_done;
static volatile uint64_t loading_until_us;

static void __no_inline_not_in_flash_func(flash_disk_commit)(void *param) {
    (void)param;
    const uint8_t *data = gal_disk_data();
    uint16_t blocks = gal_disk_dirty_blocks();
    for (unsigned b = 0; b < GAL_DISK_BLOCKS; b++) {
        if (!(blocks & (1u << b))) continue;
        uint32_t off = FLASH_DISK_OFFSET + b * GAL_DISK_BLOCK_SIZE;
        flash_range_erase(off, GAL_DISK_BLOCK_SIZE);
        flash_range_program(off, data + b * GAL_DISK_BLOCK_SIZE,
                            GAL_DISK_BLOCK_SIZE);
    }
    gal_disk_clear_dirty();
}

static int16_t audio_ring[AUDIO_RING_SIZE];
static volatile uint32_t audio_head;   // written by core1 (producer)
static volatile uint32_t audio_tail;   // written by core0 (consumer)

static void audio_render_to_ring(uint32_t n) {
    uint32_t h = audio_head, t = audio_tail;
    if (h - t > AUDIO_RING_SIZE - n) return;   // drop frame if host is too slow
    uint32_t idx = h & AUDIO_RING_MASK;
    uint32_t first = AUDIO_RING_SIZE - idx;
    if (first > n) first = n;
    ay_render(&audio_ring[idx], first);
    if (n > first) ay_render(&audio_ring[0], n - first);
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

static void key_service(uint64_t now) {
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
    out[SCREEN_SIZE * 4] = (uint8_t)(gal_color_mode() & 0x0F);
}

static inline bool core1_cmd_pending(void) {
    return reset_requested || mem_write_pending ||
           warm_start_requested || video_force;
}

static void core1_main(void) {
    flash_safe_execute_core_init();
    gal_reset();
    bool ref_valid = false;
    bool bitmap_valid = false;
    uint64_t next_us = time_us_64() + FRAME_US;

    for (;;) {
        if (reset_requested) {
            reset_requested = false;
            gal_reset();
            ref_valid = false;
            bitmap_valid = false;
        }
        if (mem_write_pending) {
            __dmb();
            const uint16_t addr = mem_write_addr;
            const uint16_t len = mem_write_len;
            for (uint16_t i = 0; i < len; i++) {
                gal_mem_write((uint16_t)(addr + i), mem_write_data[i]);
            }
            mem_write_pending = false;
            __dmb();
            ack_pending = true;
        }
        if (warm_start_requested) {
            warm_start_requested = false;
            gal_warm_start();
            __dmb();
            ack_pending = true;
        }
        if (video_force) {
            video_force = false;
            ref_valid = false;
            bitmap_valid = false;
        }
        if (gal_disk_commit_pending()) {
            gal_disk_clear_commit();
            __dmb();
            disk_commit_requested = true;
            __sev();
            while (!disk_commit_done) __wfe();
            __dmb();
            disk_commit_done = false;
            __dmb();
        }

        uint64_t now = time_us_64();
        if ((int64_t)(now - next_us) >= 0) {
            gal_run_frame();
            audio_render_to_ring(AUDIO_FRAME_SAMPLES);
            if (!video_sending && (!ref_valid || gal_video_dirty())) {
                gal_clear_video_dirty();
                build_video(video_mailbox);
                ref_valid = true;
                __dmb();
                video_sending = true;
            }
            if (!bitmap_sending && (gal_color_mode() & 8) &&
                (!bitmap_valid || gal_bitmap_dirty())) {
                gal_clear_bitmap_dirty();
                memcpy(bitmap_mailbox, gal_bitmap(), BITMAP_SIZE);
                bitmap_valid = true;
                __dmb();
                bitmap_sending = true;
            }

            next_us += FRAME_US;
            now = time_us_64();
            if ((int64_t)(now - next_us) > 200000) {
                next_us = now;   // emulator fell behind; resync pacing
            }
        } else if (!core1_cmd_pending()) {
            best_effort_wfe_or_timeout(from_us_since_boot(next_us));
        }
    }
}

// --- USB CDC protocol (A5 5A | type | len_lo len_hi | payload | checksum) ---

static void send_frame2(uint8_t type, const uint8_t *d1, uint16_t l1,
                        const uint8_t *d2, uint16_t l2) {
    uint16_t len = (uint16_t)(l1 + l2);
    uint8_t hdr[5] = { PROTO_SYNC0, PROTO_SYNC1, type, (uint8_t)len, (uint8_t)(len >> 8) };
    uint8_t sum = 0;
    for (int i = 2; i < 5; i++) sum += hdr[i];
    for (uint16_t i = 0; i < l1; i++) sum += d1[i];
    for (uint16_t i = 0; i < l2; i++) sum += d2[i];
    tud_cdc_write(hdr, 5);
    if (l1) tud_cdc_write(d1, l1);
    if (l2) tud_cdc_write(d2, l2);
    tud_cdc_write(&sum, 1);
    tud_cdc_write_flush();
}

static void send_frame(uint8_t type, const uint8_t *data, uint16_t len) {
    send_frame2(type, data, len, NULL, 0);
}

static void handle_frame(uint8_t type, const uint8_t *payload, uint16_t len) {
    if (type == CMD_KEY && len == 2) {
        key_event(payload[0], payload[1] != 0);
    } else if (type == CMD_RESET && len == 0) {
        reset_requested = true;
        __dmb();
        __sev();
        keys_clear();
    } else if (type == CMD_WRITE_MEM && len >= 2 && len <= sizeof(mem_write_data) + 2) {
        mem_write_addr = (uint16_t)(payload[0] | ((uint16_t)payload[1] << 8));
        mem_write_len = (uint16_t)(len - 2);
        memcpy(mem_write_data, payload + 2, mem_write_len);
        __dmb();
        mem_write_pending = true;
        __dmb();
        __sev();
        loading_until_us = time_us_64() + 500000;
    } else if (type == CMD_WARM_START && len == 0) {
        warm_start_requested = true;
        __dmb();
        __sev();
        loading_until_us = time_us_64() + 500000;
    }
}

static uint8_t rx_type, rx_payload[MEM_WRITE_MAX + 2], rx_sum;
static uint16_t rx_len, rx_pos, rx_len_full;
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
        rx_len = rx_len_full;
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
    gal_disk_load((const uint8_t *)(XIP_BASE + FLASH_DISK_OFFSET), GAL_DISK_SIZE);
    multicore_launch_core1(core1_main);

    bool was_connected = false;
    for (;;) {
        tud_task();

        bool connected = tud_cdc_connected();
        if (connected && !was_connected) {
            video_force = true;
            __dmb();
            __sev();
            audio_tail = audio_head;   // drop stale audio before the link starts
        }
        was_connected = connected;

        led_mode_t lm;
        uint64_t now_us = time_us_64();
        if (!connected) {
            lm = LED_WAIT;                    // blue breathing: waiting for web app
        } else if (now_us < loading_until_us) {
            lm = LED_LOADING;                 // yellow blink: .GTP loading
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
            bitmap_sending = false;
            keys_clear();   // never leave a key stuck when the host disappears
            audio_tail = audio_head;
        }

        key_service(now_us);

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

        if (bitmap_sending) {
            __dmb();
            if (connected && tud_cdc_write_available() >= BITMAP_SIZE + 6) {
                send_frame(RSP_BITMAP, bitmap_mailbox, BITMAP_SIZE);
                __dmb();
                bitmap_sending = false;
            }
        }

        if (connected) {
            uint32_t avail = audio_head - audio_tail;
            if (avail) {
                uint32_t n = avail > AUDIO_FRAME_SAMPLES ? AUDIO_FRAME_SAMPLES : avail;
                uint32_t bytes = n * 2u;
                if (tud_cdc_write_available() >= bytes + 6u) {
                    uint32_t idx = audio_tail & AUDIO_RING_MASK;
                    uint32_t first = AUDIO_RING_SIZE - idx;
                    if (first > n) first = n;
                    uint32_t second = n - first;
                    send_frame2(RSP_AUDIO,
                                (const uint8_t *)&audio_ring[idx], (uint16_t)(first * 2u),
                                second ? (const uint8_t *)&audio_ring[0] : NULL,
                                (uint16_t)(second * 2u));
                    __dmb();
                    audio_tail += n;
                }
            }
        }

        if (disk_commit_requested) {
            __dmb();
            disk_commit_requested = false;
            (void)flash_safe_execute(flash_disk_commit, NULL, 2000);
            __dmb();
            disk_commit_done = true;
            __sev();
        }

        // Idle until the next USB IRQ / key-service tick instead of spinning.
        best_effort_wfe_or_timeout(make_timeout_time_us(1000));
    }
}
