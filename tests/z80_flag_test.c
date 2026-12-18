// Exhaustive ALU/flag conformance test for the host-build Z80 core helpers.
// Includes z80.c directly so the static flag-formula helpers are testable;
// references below use independent arithmetic (no shared formulas/LUTs).
#define Z80_NO_STDIO
#include "../firmware/src/z80.c"

#include <stdio.h>
#include <string.h>

static unsigned failures;
static unsigned checks;

static void expect(uint8_t got, uint8_t want, const char *what, unsigned a,
                   unsigned b, unsigned cy) {
  checks++;
  if (got != want) {
    if (failures < 10)
      printf("FAIL %s a=%02X b=%02X cy=%u: got %02X want %02X\n", what, a, b, cy,
             got, want);
    failures++;
  }
}

static uint8_t ref_szxy(uint8_t r) {
  uint8_t f = 0;
  if (r & 0x80) f |= 0x80;
  if (r == 0) f |= 0x40;
  if (r & 0x20) f |= 0x20;
  if (r & 0x08) f |= 0x08;
  return f;
}

static bool ref_parity(uint8_t v) {
  unsigned n = 0;
  for (int i = 0; i < 8; i++) n += (v >> i) & 1;
  return (n & 1) == 0;
}

static uint8_t ref_add_flags(uint8_t a, uint8_t b, bool cy) {
  uint16_t wide = (uint16_t)a + b + (cy ? 1 : 0);
  uint8_t res = (uint8_t)wide;
  uint8_t f = ref_szxy(res);
  if (((int)(a & 0x0F) + (int)(b & 0x0F) + (cy ? 1 : 0)) > 0x0F) f |= 0x10;
  int sr = (int)(int8_t)a + (int)(int8_t)b + (cy ? 1 : 0);
  if (sr > 127 || sr < -128) f |= 0x04;
  if (wide > 0xFF) f |= 0x01;
  return f;
}

static uint8_t ref_sub_flags(uint8_t a, uint8_t b, bool cy) {
  int wide = (int)a - (int)b - (cy ? 1 : 0);
  uint8_t res = (uint8_t)wide;
  uint8_t f = (uint8_t)(ref_szxy(res) | 0x02);
  if (((int)(a & 0x0F) - (int)(b & 0x0F) - (cy ? 1 : 0)) < 0) f |= 0x10;
  int sr = (int)(int8_t)a - (int)(int8_t)b - (cy ? 1 : 0);
  if (sr > 127 || sr < -128) f |= 0x04;
  if (wide < 0) f |= 0x01;
  return f;
}

static uint8_t ref_logic_flags(uint8_t res, bool hf) {
  uint8_t f = ref_szxy(res);
  if (hf) f |= 0x10;
  if (ref_parity(res)) f |= 0x04;
  return f;
}

static void test_union_layout(void) {
  z80 z;
  memset(&z, 0, sizeof(z));
  z.f = 0x01; expect(z.cf, 1, "layout.cf", 0, 0, 0);
  z.f = 0x02; expect(z.nf, 1, "layout.nf", 0, 0, 0);
  z.f = 0x04; expect(z.pf, 1, "layout.pf", 0, 0, 0);
  z.f = 0x08; expect(z.xf, 1, "layout.xf", 0, 0, 0);
  z.f = 0x10; expect(z.hf, 1, "layout.hf", 0, 0, 0);
  z.f = 0x20; expect(z.yf, 1, "layout.yf", 0, 0, 0);
  z.f = 0x40; expect(z.zf, 1, "layout.zf", 0, 0, 0);
  z.f = 0x80; expect(z.sf, 1, "layout.sf", 0, 0, 0);
  z.f = 0xFF;
  expect(get_f(&z), 0xFF, "get_f", 0, 0, 0);
  set_f(&z, 0x5A);
  expect(get_f(&z), 0x5A, "set_f", 0, 0, 0);
}

static void test_add_sub(void) {
  z80 z;
  memset(&z, 0, sizeof(z));
  for (unsigned a = 0; a < 256; a++) {
    for (unsigned b = 0; b < 256; b++) {
      for (unsigned cy = 0; cy < 2; cy++) {
        memset(&z, 0, sizeof(z));
        uint8_t res = addb(&z, (uint8_t)a, (uint8_t)b, cy != 0);
        expect(res, (uint8_t)(a + b + cy), "addb.result", a, b, cy);
        expect(z.f, ref_add_flags((uint8_t)a, (uint8_t)b, cy != 0),
               "addb.flags", a, b, cy);

        memset(&z, 0, sizeof(z));
        res = subb(&z, (uint8_t)a, (uint8_t)b, cy != 0);
        expect(res, (uint8_t)(a - b - cy), "subb.result", a, b, cy);
        expect(z.f, ref_sub_flags((uint8_t)a, (uint8_t)b, cy != 0),
               "subb.flags", a, b, cy);
      }
    }
  }
}

static void test_inc_dec(void) {
  z80 z;
  for (unsigned a = 0; a < 256; a++) {
    for (unsigned cf = 0; cf < 2; cf++) {
      uint8_t res = (uint8_t)(a + 1);
      uint8_t want = (uint8_t)(cf | ref_szxy(res));
      if ((a & 0x0F) == 0x0F) want |= 0x10;
      if ((int)(int8_t)a + 1 > 127) want |= 0x04;
      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      uint8_t got = inc(&z, (uint8_t)a);
      expect(got, res, "inc.result", a, 0, cf);
      expect(z.f, want, "inc.flags", a, 0, cf);

      res = (uint8_t)(a - 1);
      want = (uint8_t)(cf | 0x02 | ref_szxy(res));
      if ((a & 0x0F) == 0) want |= 0x10;
      if ((int)(int8_t)a - 1 < -128) want |= 0x04;
      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      got = dec(&z, (uint8_t)a);
      expect(got, res, "dec.result", a, 0, cf);
      expect(z.f, want, "dec.flags", a, 0, cf);
    }
  }
}

static void test_logic_cp(void) {
  z80 z;
  for (unsigned a = 0; a < 256; a++) {
    for (unsigned v = 0; v < 256; v++) {
      memset(&z, 0, sizeof(z));
      z.a = (uint8_t)a;
      land(&z, (uint8_t)v);
      expect(z.a, (uint8_t)(a & v), "land.a", a, v, 0);
      expect(z.f, ref_logic_flags((uint8_t)(a & v), true), "land.flags", a, v, 0);

      memset(&z, 0, sizeof(z));
      z.a = (uint8_t)a;
      lxor(&z, (uint8_t)v);
      expect(z.a, (uint8_t)(a ^ v), "lxor.a", a, v, 0);
      expect(z.f, ref_logic_flags((uint8_t)(a ^ v), false), "lxor.flags", a, v, 0);

      memset(&z, 0, sizeof(z));
      z.a = (uint8_t)a;
      lor(&z, (uint8_t)v);
      expect(z.a, (uint8_t)(a | v), "lor.a", a, v, 0);
      expect(z.f, ref_logic_flags((uint8_t)(a | v), false), "lor.flags", a, v, 0);

      if (v == 0) {
        memset(&z, 0, sizeof(z));
        z.a = (uint8_t)a;
        cp(&z, (uint8_t)v);
        expect(z.a, (uint8_t)a, "cp.a", a, v, 0);
        uint8_t want = (uint8_t)((ref_sub_flags((uint8_t)a, (uint8_t)v, false) &
                                  ~0x28u) |
                                 (v & 0x28u));
        expect(z.f, want, "cp.flags", a, v, 0);
      }
    }
  }
}

static void test_cb(void) {
  z80 z;
  for (unsigned v = 0; v < 256; v++) {
    for (unsigned cf = 0; cf < 2; cf++) {
      uint8_t res, c;
      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      c = (uint8_t)(v >> 7);
      res = (uint8_t)((v << 1) | c);
      expect(cb_rlc(&z, (uint8_t)v), res, "rlc.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "rlc.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      c = (uint8_t)(v & 1);
      res = (uint8_t)((v >> 1) | (c << 7));
      expect(cb_rrc(&z, (uint8_t)v), res, "rrc.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "rrc.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      c = (uint8_t)(v >> 7);
      res = (uint8_t)((v << 1) | cf);
      expect(cb_rl(&z, (uint8_t)v), res, "rl.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "rl.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      z.f = cf ? 0x01 : 0;
      c = (uint8_t)(v & 1);
      res = (uint8_t)((v >> 1) | (cf << 7));
      expect(cb_rr(&z, (uint8_t)v), res, "rr.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "rr.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      c = (uint8_t)(v >> 7);
      res = (uint8_t)(v << 1);
      expect(cb_sla(&z, (uint8_t)v), res, "sla.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "sla.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      c = (uint8_t)(v >> 7);
      res = (uint8_t)((v << 1) | 1);
      expect(cb_sll(&z, (uint8_t)v), res, "sll.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "sll.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      c = (uint8_t)(v & 1);
      res = (uint8_t)((v >> 1) | (v & 0x80));
      expect(cb_sra(&z, (uint8_t)v), res, "sra.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "sra.flags", v, 0, cf);

      memset(&z, 0, sizeof(z));
      c = (uint8_t)(v & 1);
      res = (uint8_t)(v >> 1);
      expect(cb_srl(&z, (uint8_t)v), res, "srl.res", v, 0, cf);
      expect(z.f, ref_logic_flags(res, false) | c, "srl.flags", v, 0, cf);
    }
    for (unsigned n = 0; n < 8; n++) {
      for (unsigned cf = 0; cf < 2; cf++) {
        uint8_t res = (uint8_t)(v & (1u << n));
        uint8_t want = (uint8_t)((cf ? 0x01 : 0) | (res & 0x80) | 0x10 |
                                 (v & 0x28));
        if (res == 0) want |= 0x40 | 0x04;
        memset(&z, 0, sizeof(z));
        z.f = cf ? 0x01 : 0;
        expect(cb_bit(&z, (uint8_t)v, (uint8_t)n), res, "bit.res", v, n, cf);
        expect(z.f, want, "bit.flags", v, n, cf);
      }
    }
  }
}

int main(void) {
  test_union_layout();
  test_add_sub();
  test_inc_dec();
  test_logic_cp();
  test_cb();
  if (failures) {
    printf("Z80 flags: FAILED (%u failures / %u checks)\n", failures, checks);
    return 1;
  }
  printf("Z80 flags: PASSED (%u checks)\n", checks);
  return 0;
}
