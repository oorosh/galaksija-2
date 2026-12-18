#ifndef Z80_Z80_H_
#define Z80_Z80_H_

#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>

typedef struct z80 z80;
struct z80 {
  uint8_t (*read_byte)(void*, uint16_t);
  void (*write_byte)(void*, uint16_t, uint8_t);
  uint8_t (*port_in)(z80*, uint8_t);
  void (*port_out)(z80*, uint8_t, uint8_t);
  void* userdata;

  // Optional 256-entry page tables for fast memory access. A non-NULL page
  // bypasses the callback; NULL entries fall back to read_byte/write_byte.
  const uint8_t **read_pages;
  uint8_t **write_pages;

  unsigned long cyc; // cycle count (t-states)

  uint16_t pc, sp, ix, iy; // special purpose registers
  uint16_t mem_ptr; // "wz" register
  uint8_t a, b, c, d, e, h, l; // main registers
  uint8_t a_, b_, c_, d_, e_, h_, l_, f_; // alternate registers
  uint8_t i, r; // interrupt vector, memory refresh

  // Z80 F register: sign, zero, yf, half-carry, xf, parity/overflow,
  // negative, carry (bit 7..0). Accessible whole via f or as bitfields.
  union {
    uint8_t f;
    struct {
      bool cf : 1, nf : 1, pf : 1, xf : 1, hf : 1, yf : 1, zf : 1, sf : 1;
    };
  };

  uint8_t iff_delay;
  uint8_t interrupt_mode;
  uint8_t int_data;
  bool iff1 : 1, iff2 : 1;
  bool halted : 1;
  bool int_pending : 1, nmi_pending : 1;
};

void z80_init(z80* const z);
void z80_step(z80* const z);
void z80_run_until(z80* const z, uint32_t target_cycles);
void z80_debug_output(z80* const z);
void z80_gen_nmi(z80* const z);
void z80_gen_int(z80* const z, uint8_t data);

#endif // Z80_Z80_H_
