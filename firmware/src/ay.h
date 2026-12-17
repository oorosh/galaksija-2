#ifndef GAL_AY_H
#define GAL_AY_H

#include <stdint.h>

// Galaksija 2.0 sound: YM2149 / AY-3-8910-compatible PSG.
// Hardware contract:
//   clock = 3.072 MHz (CPU clock)
//   port 0x00 (alias 0xBE): register select (write)
//   port 0x01 (alias 0xBF): register data (write)
//   16 registers, standard AY-3-8910 register model (tone A/B/C, noise,
//   mixer, volume/envelope, envelope period/shape).

#define AY_CLOCK       3072000u
#define AY_SAMPLE_RATE 22050u

void ay_reset(void);
void ay_select(uint8_t reg);
void ay_write(uint8_t value);
void ay_render(int16_t *out, uint32_t count);
uint8_t ay_get_reg(uint8_t reg);   // test/conformance introspection

#endif
