#ifndef GAL_BOOTANIM_H
#define GAL_BOOTANIM_H

#include <stdint.h>

// Galaksija 2.0 power-on animation, 32x16 characters + 512 attributes.
// "Designed in 1986": starfield, rotating spiral galaxy, logo reveal and
// a loading bar, all drawn with the original Galaksija block-graphics cells.

#define BOOTANIM_FRAMES 200   // 4.0 s at 50 Hz

void bootanim_render(int frame, uint8_t *screen, uint8_t *attrs);

#endif
