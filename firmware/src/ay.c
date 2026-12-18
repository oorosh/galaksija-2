#include "ay.h"

#include <stdbool.h>
#include <string.h>

// Fixed-point sample clock: clock cycles * 256 per output sample.
#define AY_FP 256u
#define AY_STEP ((((uint64_t)AY_CLOCK * AY_FP) + AY_SAMPLE_RATE / 2) / AY_SAMPLE_RATE)

// 32-level logarithmic volume table (~1.5 dB/step), 0..255.
static const uint8_t vol_table[32] = {
    0, 1, 2, 2, 2, 3, 3, 4, 5, 6, 7, 8, 10, 11, 14, 16,
    19, 23, 27, 32, 38, 45, 54, 64, 76, 90, 108, 128, 152, 181, 215, 255
};

static uint8_t regs[16];
static uint8_t selected;

static uint32_t tone_phase[3];
static uint8_t tone_out[3];
static uint32_t noise_phase;
static uint32_t lfsr;
static uint8_t noise_out;
static uint32_t env_phase;
static int8_t env_count;
static uint8_t env_attack;      // 0x00 or 0x1F
static uint8_t env_alt, env_hold, env_holding;

static void env_init(void) {
    uint8_t shape = regs[13] & 0x0F;
    env_attack = (shape & 0x04) ? 0x1F : 0x00;
    if ((shape & 0x08) == 0) {
        env_hold = 1;
        env_alt = (env_attack != 0) ? 1 : 0;
    } else {
        env_hold = shape & 0x01;
        env_alt = (shape & 0x02) ? 1 : 0;
    }
    env_count = 0x1F;
    env_holding = 0;
}

static void env_step(void) {
    if (env_holding) return;
    if (env_count > 0) {
        env_count--;
    } else {
        if (env_hold) {
            if (env_alt) env_attack ^= 0x1F;
            env_holding = 1;
            env_count = 0;
        } else {
            if (env_alt) env_attack ^= 0x1F;
            env_count = 0x1F;
        }
    }
}

void ay_reset(void) {
    memset(regs, 0, sizeof(regs));
    selected = 0;
    memset(tone_phase, 0, sizeof(tone_phase));
    memset(tone_out, 0, sizeof(tone_out));
    noise_phase = 0;
    lfsr = 1;                     // 17-bit LFSR, seed 1
    noise_out = 0;
    env_phase = 0;
    env_attack = 0;
    env_alt = env_hold = env_holding = 0;
    env_count = 0x1F;
    env_init();
}

void ay_select(uint8_t reg) {
    selected = reg & 0x0F;
}

void ay_write(uint8_t value) {
    regs[selected] = value;
    if (selected == 13) env_init();
}

uint8_t ay_get_reg(uint8_t reg) {
    return regs[reg & 0x0F];
}

void ay_render(int16_t *out, uint32_t count) {
    if (!count) return;

    // Hoist register-derived state out of the sample loop.
    uint32_t tone_thresh[3];
    uint8_t tone_off[3];
    uint8_t noise_off[3];
    uint8_t use_env[3];
    int32_t fixed_vol[3];
    uint8_t mixer = regs[7];
    uint32_t tph0 = tone_phase[0], tph1 = tone_phase[1], tph2 = tone_phase[2];
    uint8_t to0 = tone_out[0], to1 = tone_out[1], to2 = tone_out[2];

    for (int ch = 0; ch < 3; ch++) {
        uint16_t tp = (uint16_t)(regs[ch * 2] | ((regs[ch * 2 + 1] & 0x0F) << 8));
        if (tp == 0) tp = 1;
        tone_thresh[ch] = (uint32_t)tp * 8u * AY_FP;
        tone_off[ch] = (uint8_t)((mixer >> ch) & 1u);
        noise_off[ch] = (uint8_t)((mixer >> (ch + 3)) & 1u);
        uint8_t v = regs[8 + ch];
        if (v & 0x10) {
            use_env[ch] = 1;
            fixed_vol[ch] = 0;
        } else {
            uint8_t nv = v & 0x0F;
            use_env[ch] = 0;
            fixed_vol[ch] = vol_table[nv ? (uint8_t)(nv * 2 + 1) : 0];
        }
    }

    uint8_t np = regs[6] & 0x1F;
    if (np == 0) np = 1;
    uint32_t noise_thresh = (uint32_t)np * 16u * AY_FP;

    uint16_t ep = (uint16_t)(regs[11] | (regs[12] << 8));
    if (ep == 0) ep = 1;
    uint32_t env_thresh = (uint32_t)ep * 8u * AY_FP;

    uint32_t nph = noise_phase;
    uint32_t lfsr_local = lfsr;
    uint8_t nout = noise_out;
    uint32_t eph = env_phase;

    uint8_t any_env = use_env[0] | use_env[1] | use_env[2];
    if (!any_env && fixed_vol[0] == 0 && fixed_vol[1] == 0 && fixed_vol[2] == 0) {
        memset(out, 0, count * sizeof(int16_t));
        return;
    }
    int32_t env_vol = vol_table[(env_count ^ env_attack) & 0x1F];
    uint8_t any_noise = (uint8_t)((!noise_off[0]) | (!noise_off[1]) | (!noise_off[2]));
    int32_t ch_vol0 = use_env[0] ? env_vol : fixed_vol[0];
    int32_t ch_vol1 = use_env[1] ? env_vol : fixed_vol[1];
    int32_t ch_vol2 = use_env[2] ? env_vol : fixed_vol[2];

    for (uint32_t i = 0; i < count; i++) {
        // Tone generators A/B/C: square wave, f = clock / (16 * TP).
        tph0 += AY_STEP;
        while (tph0 >= tone_thresh[0]) {
            tph0 -= tone_thresh[0];
            to0 ^= 1u;
        }
        tph1 += AY_STEP;
        while (tph1 >= tone_thresh[1]) {
            tph1 -= tone_thresh[1];
            to1 ^= 1u;
        }
        tph2 += AY_STEP;
        while (tph2 >= tone_thresh[2]) {
            tph2 -= tone_thresh[2];
            to2 ^= 1u;
        }

        // Noise generator LFSR: f = clock / (16 * NP), 17-bit polynomial.
        if (any_noise) {
            nph += AY_STEP;
            while (nph >= noise_thresh) {
                nph -= noise_thresh;
                if (lfsr_local & 1u) lfsr_local ^= 0x24000u;
                lfsr_local >>= 1;
                nout = (uint8_t)(lfsr_local & 1u);
            }
        }

        // Envelope generator: 32 half-steps (YM2149), 8*EP clocks per step.
        if (any_env && !env_holding) {
            eph += AY_STEP;
            bool changed = false;
            while (eph >= env_thresh) {
                eph -= env_thresh;
                env_step();
                changed = true;
            }
            if (changed) {
                env_vol = vol_table[(env_count ^ env_attack) & 0x1F];
                if (use_env[0]) ch_vol0 = env_vol;
                if (use_env[1]) ch_vol1 = env_vol;
                if (use_env[2]) ch_vol2 = env_vol;
            }
        }

        int32_t sum = 0;
        if ((to0 | tone_off[0]) && (nout | noise_off[0])) sum += ch_vol0;
        if ((to1 | tone_off[1]) && (nout | noise_off[1])) sum += ch_vol1;
        if ((to2 | tone_off[2]) && (nout | noise_off[2])) sum += ch_vol2;
        out[i] = (int16_t)(sum * 42);   // 3 * 255 * 42 = 32130 max
    }

    tone_phase[0] = tph0;
    tone_phase[1] = tph1;
    tone_phase[2] = tph2;
    tone_out[0] = to0;
    tone_out[1] = to1;
    tone_out[2] = to2;
    noise_phase = nph;
    lfsr = lfsr_local;
    noise_out = nout;
    env_phase = eph;
}
