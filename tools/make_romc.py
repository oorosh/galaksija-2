#!/usr/bin/env python3
"""Build the Galaksija 2.0 extension ROM C (R11/R8).

ROM C is an 8 KB EPROM mapped at 0x8000-0x9FFF. While port 0x82 bit 0 = 1
(reset state) its first 4 KB also overlay ROM A at 0x0000-0x0FFF, so the Z80
reset vector enters ROM C's cold-start code.  That code reveals the untouched
ROM A, performs the normal Galaksija boot, initialises ROM B, redirects the
BASIC command link at RAM 0x2BA9 to ROM C and enters BASIC.  Commands:
SOUND, PLAY, COLOR, PLOT, LINE, CIRCLE.  See docs/SPEC.md section 6.

Outputs:
  assets/rom_c.bin        8 KiB ROM image
  firmware/src/romc.h     embedded C array (used by emu.c)

Usage: python3 tools/make_romc.py
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_BIN = os.path.join(ROOT, "assets", "rom_c.bin")
OUT_HDR = os.path.join(ROOT, "firmware", "src", "romc.h")

BASE = 0x8000
SIZE = 0x2000

# Fixed layout: command-table handler codes carry only a 3-bit page selector
# ($A0-$A7 -> 0x8000 + page*0x400) plus a low byte.
ROM_ENTRY = 0x8000
COLD = 0x8010
ROMC_LINK = 0x8060
ROMC_MISS = 0x80C0
CMD_TABLE = 0x8100
SOUND_CMD = 0x8400
PLAY_CMD = 0x8800
NOTE_TABLE = 0x8C00
MIX_TABLE = 0x8D00
COLOR_CMD = 0x9000
PLOT_CMD = 0x9400
LINE_CMD = 0x9800
CIRCLE_CMD = 0x9C00
MASK_TABLE = 0x9E00
Y_TABLE = 0x9F00


class Asm:
    """Tiny self-contained Z80 emitter for the instructions ROM C needs."""

    def __init__(self, base):
        self.base = base
        self.buf = bytearray()
        self.labels = {}
        self.fixups = []

    @property
    def pc(self):
        return self.base + len(self.buf)

    def at(self, addr):
        assert addr >= self.pc, (hex(addr), hex(self.pc))
        self.buf.extend(b"\x00" * (addr - self.pc))

    def emit(self, *bs):
        self.buf.extend(bs)

    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = self.pc

    def word(self, value):
        if isinstance(value, str):
            self.fixups.append((len(self.buf), value, "abs"))
            self.emit(0, 0)
        else:
            self.emit(value & 0xFF, (value >> 8) & 0xFF)

    def rel(self, name):
        self.fixups.append((len(self.buf), name, "rel"))
        self.emit(0)

    def resolve(self):
        for pos, name, kind in self.fixups:
            target = self.labels[name]
            if kind == "abs":
                self.buf[pos] = target & 0xFF
                self.buf[pos + 1] = (target >> 8) & 0xFF
            else:
                rel = target - (self.base + pos + 1)
                assert -128 <= rel <= 127, (name, rel)
                self.buf[pos] = rel & 0xFF

    # --- instructions used by ROM C --------------------------------------
    def xor_a(self): self.emit(0xAF)
    def or_a(self): self.emit(0xB7)
    def or_ind_hl(self): self.emit(0xB6)
    def im1(self): self.emit(0xED, 0x56)
    def ld_iy_nn(self, nn):
        self.emit(0xFD, 0x21)
        self.word(nn)
    def ld_ind_hl_l(self): self.emit(0x75)
    def ld_b_l(self): self.emit(0x45)
    def inc_ind_hl(self): self.emit(0x34)
    def dec_sp(self): self.emit(0x3B)
    def ld_sp_nn(self, nn): self.emit(0x31, nn & 0xFF, nn >> 8)
    def ld_ind_hl_b(self): self.emit(0x70)
    def or_c(self): self.emit(0xB1)
    def add_a_a(self): self.emit(0x87)
    def add_a_d(self): self.emit(0x82)
    def add_a_n(self, n): self.emit(0xC6, n)
    def and_n(self, n): self.emit(0xE6, n)
    def or_n(self, n): self.emit(0xF6, n)
    def cp_n(self, n): self.emit(0xFE, n)
    def sub_n(self, n): self.emit(0xD6, n)
    def ld_a_n(self, n): self.emit(0x3E, n)
    def ld_a_h(self): self.emit(0x7C)
    def ld_a_l(self): self.emit(0x7D)
    def ld_a_d(self): self.emit(0x7A)
    def ld_a_e(self): self.emit(0x7B)
    def ld_a_b(self): self.emit(0x78)
    def ld_l_a(self): self.emit(0x6F)
    def ld_h_a(self): self.emit(0x67)
    def ld_h_l(self): self.emit(0x65)
    def ld_d_h(self): self.emit(0x54)
    def ld_e_a(self): self.emit(0x5F)
    def ld_d_n(self, n): self.emit(0x16, n)
    def ld_e_ind_hl(self): self.emit(0x5E)
    def ld_d_ind_hl(self): self.emit(0x56)
    def ld_hl_nn(self, nn):
        self.emit(0x21)
        self.word(nn)
    def ld_de_nn(self, nn):
        self.emit(0x11)
        self.word(nn)
    def ld_ind_nn_hl(self, nn): self.emit(0x22, nn & 0xFF, nn >> 8)
    def add_hl_de(self): self.emit(0x19)
    def out_n_a(self, n): self.emit(0xD3, n)
    def in_a_n(self, n): self.emit(0xDB, n)
    def call_nn(self, nn):
        self.emit(0xCD)
        self.word(nn)
    def jp_nn(self, nn):
        self.emit(0xC3)
        self.word(nn)
    def jp_hl(self): self.emit(0xE9)
    def jp_nc(self, target):
        self.emit(0xD2)
        self.word(target)
    def jr_nz(self, target):
        self.emit(0x20)
        self.rel(target)
    def jr_z(self, target):
        self.emit(0x28)
        self.rel(target)
    def jr_c(self, target):
        self.emit(0x38)
        self.rel(target)
    def jr_nc(self, target):
        self.emit(0x30)
        self.rel(target)
    def push_de(self): self.emit(0xD5)
    def push_hl(self): self.emit(0xE5)
    def pop_de(self): self.emit(0xD1)
    def pop_hl(self): self.emit(0xE1)
    def pop_af(self): self.emit(0xF1)
    def pop_bc(self): self.emit(0xC1)
    def ex_sp_hl(self): self.emit(0xE3)
    def rst8(self): self.emit(0xCF)
    def rst10(self): self.emit(0xD7)
    def rst30(self): self.emit(0xF7)
    def ret(self): self.emit(0xC9)
    def inc_hl(self): self.emit(0x23)
    def inc_l(self): self.emit(0x2C)
    def dec_bc(self): self.emit(0x0B)
    def bit7_h(self): self.emit(0xCB, 0x7C)
    def halt(self): self.emit(0x76)
    def ei(self): self.emit(0xFB)
    # extended helpers for graphics/storage commands
    def ld_a_c(self): self.emit(0x79)
    def ld_b_a(self): self.emit(0x47)
    def ld_c_a(self): self.emit(0x4F)
    def ld_b_c(self): self.emit(0x41)
    def ld_c_e(self): self.emit(0x4B)
    def ld_d_a(self): self.emit(0x57)
    def ld_h_n(self, n): self.emit(0x26, n)
    def ld_bc_nn(self, nn): self.emit(0x01, nn & 0xFF, (nn >> 8) & 0xFF)
    def ld_ind_hl_d(self): self.emit(0x72)
    def ld_ind_hl_a(self): self.emit(0x77)
    def ld_ind_hl_e(self): self.emit(0x73)
    def ld_a_ind_hl(self): self.emit(0x7E)
    def add_a_b(self): self.emit(0x80)
    def add_a_c(self): self.emit(0x81)
    def add_a_e(self): self.emit(0x83)
    def add_a_h(self): self.emit(0x84)
    def add_a_l(self): self.emit(0x85)
    def or_l(self): self.emit(0xB5)
    def and_d(self): self.emit(0xA2)
    def adc_a_n(self, n): self.emit(0xCE, n)
    def neg(self): self.emit(0xED, 0x44)
    def cpl(self): self.emit(0x2F)
    def srl_a(self): self.emit(0xCB, 0x3F)
    def bit7_a(self): self.emit(0xCB, 0x7F)
    def sbc_hl_de(self): self.emit(0xED, 0x52)
    def inc_a(self): self.emit(0x3C)
    def dec_a(self): self.emit(0x3D)
    def ret_nc(self): self.emit(0xD0)
    def add_hl_sp(self): self.emit(0x39)
    def add_hl_hl(self): self.emit(0x29)
    def ld_sp_hl(self): self.emit(0xF9)
    def push_ix(self): self.emit(0xDD, 0xE5)
    def pop_ix(self): self.emit(0xDD, 0xE1)
    def ld_a_ix(self, d): self.emit(0xDD, 0x7E, d)
    def ld_ix_a(self, d): self.emit(0xDD, 0x77, d)
    def ld_l_ix(self, d): self.emit(0xDD, 0x6E, d)
    def ld_h_ix(self, d): self.emit(0xDD, 0x66, d)
    def add_a_ix(self, d): self.emit(0xDD, 0x86, d)
    def sub_ix(self, d): self.emit(0xDD, 0x96, d)
    def cp_ix(self, d): self.emit(0xDD, 0xBE, d)
    def bit7_ix(self, d): self.emit(0xDD, 0xCB, d, 0x7E)
    def jp_z(self, target):
        self.emit(0xCA); self.word(target)
    def jp_nz(self, target):
        self.emit(0xC2); self.word(target)
    def jp_c(self, target):
        self.emit(0xDA); self.word(target)
    def jp_m(self, target):
        self.emit(0xFA); self.word(target)
    def jr_nn(self, target):
        self.emit(0x18); self.rel(target)


def note_period(midi):
    """MIDI note -> 12-bit YM2149 tone period at 3.072 MHz (A4 = 440 Hz)."""
    tp = 3072000.0 / (16.0 * 440.0 * (2.0 ** ((midi - 69) / 12.0)))
    return max(1, min(4095, int(round(tp))))


def build():
    a = Asm(BASE)

    # --- Reset overlay entry and cold boot --------------------------------
    # Offset 0 also appears at 0x0000 while the port 0x82 bit 0 overlay is 1.
    a.at(ROM_ENTRY)
    a.jp_nn(COLD)

    a.at(COLD)
    a.xor_a()
    a.out_n_a(0x82)             # clear overlay -> untouched ROM A visible
    a.im1()
    a.ld_iy_nn(0x00FD)          # ROM A's LINK3 (IRQ return target)
    a.ld_hl_nn(0x27FF)
    a.ld_ind_hl_l()
    a.ld_b_l()
    a.label("ram_loop")
    a.inc_hl()
    a.ld_ind_hl_b()
    a.inc_ind_hl()
    a.jr_nz("ram_done")
    a.or_ind_hl()
    a.jr_z("ram_loop")
    a.label("ram_done")
    a.ld_ind_nn_hl(0x2A6A)      # RAMTOP = first missing byte
    a.ld_sp_nn(0x2BAD)
    a.ld_hl_nn(0xC90B)          # RET links + TEXTHORPOS initial value
    a.push_hl()
    a.dec_sp()
    a.push_hl()
    a.call_nn(0x1000)           # ROM B init: form feed + its LINKS
    a.ld_hl_nn(ROMC_LINK)
    a.ld_ind_nn_hl(0x2BAA)      # redirect BASIC link JP target to ROM C
    a.call_nn(0x0CD3)           # ROM A NEW parameter read (DE after ldir)
    a.ld_de_nn(0x2C3A)          # BASIC start
    a.add_hl_de()
    a.ld_sp_nn(0x2C3A)
    a.push_hl()
    a.push_hl()
    a.jp_nn(0x0067)             # ROM A: LD SP,STACK / JP BASIC warm start

    # --- BASIC command link dispatcher -----------------------------------
    # Stack on entry: [candidate handler][BASIC return ...], DE = BASIC pointer.
    a.at(ROMC_LINK)
    a.ex_sp_hl()
    a.push_de()
    a.ld_de_nn(0x075B)          # ROM A's "not a command" sentinel
    a.rst10()
    a.jr_nz("link_not_catchall")
    a.ld_hl_nn(CMD_TABLE - 1)
    a.pop_de()
    a.pop_af()                  # discard saved old HL
    a.jp_nn(0x039A)             # ROM A keyword recognizer over ROM C table

    a.label("link_not_catchall")
    a.ld_a_h()
    a.and_n(0xF8)
    a.cp_n(0x20)
    a.jr_nz("link_forward")
    a.ld_a_h()
    a.and_n(0x07)
    a.emit(0x07, 0x07)          # RLCA; RLCA -> page * 4 in high byte
    a.or_n(0x80)
    a.ld_h_a()                  # HL = 0x8000 + page*0x400 + low
    a.pop_de()
    a.pop_af()                  # stack now holds the BASIC return address
    a.jp_hl()                   # enter ROM C handler

    a.label("link_forward")
    a.pop_de()
    a.ex_sp_hl()                # restore [candidate][return] for ROM B
    a.jp_nn(0x100F)             # ROM B ZALINK (scans TEXT1, specials, dispatch)

    # Reached when the ROM C keyword table has no match.
    a.at(ROMC_MISS)
    a.ld_hl_nn(0x075B)
    a.push_hl()
    a.jp_nn(0x100F)             # let ROM B scan its own keyword table

    # --- Keyword table ----------------------------------------------------
    a.at(CMD_TABLE)
    for kw, page in ((b"SOUND", 1), (b"PLAY", 2), (b"COLOR", 4),
                     (b"PLOT", 5), (b"LINE", 6), (b"CIRCLE", 7)):
        a.emit(*kw)
        a.emit(0xA0 | page, 0x00)  # $A0|page -> 0x8000 + page*0x400 + 0x00
    a.emit(0xA0, ROMC_MISS & 0xFF)  # fallback -> romc_miss (page 0)

    # --- SOUND reg,data (Galaxy Plus compatible raw YM2149 write) --------
    a.at(SOUND_CMD)
    a.pop_af()
    a.rst8()                    # EVALNUM reg -> HL
    a.ld_a_l()
    a.out_n_a(0xBE)
    a.call_nn(0x0005)           # expect ',' then EVALNUM data -> HL
    a.ld_a_l()
    a.out_n_a(0xBF)
    a.rst30()

    # --- PLAY channel,note,duration --------------------------------------
    a.at(PLAY_CMD)
    a.pop_af()
    a.push_ix()                 # save original IX (restored on return/error)
    a.rst8()                    # channel -> HL
    a.ld_a_l()
    a.cp_n(3)
    a.jp_nc("err0")
    a.push_hl()                 # [ch]
    a.call_nn(0x0005)           # ',' + note -> HL
    a.ld_a_h()
    a.or_a()
    a.jp_nz("err1")
    a.ld_a_l()
    a.cp_n(31)
    a.jp_c("err1")
    a.cp_n(96)
    a.jp_nc("err1")
    a.sub_n(31)                 # index 0..64
    a.add_a_a()                 # 2*index, 0..128
    a.push_de()                 # save BASIC text pointer across lookup
    a.ld_e_a()
    a.ld_d_n(0)
    a.ld_hl_nn(NOTE_TABLE)
    a.add_hl_de()               # HL -> period entry
    a.ld_e_ind_hl()
    a.inc_hl()
    a.ld_d_ind_hl()             # DE = 12-bit tone period
    a.push_de()                 # [period][saved DE][ch]
    a.pop_hl()                  # HL = period
    a.pop_de()                  # restore BASIC text pointer
    a.push_hl()                 # [period][ch]
    a.call_nn(0x0005)           # ',' + duration -> HL
    a.bit7_h()
    a.jp_nz("err2")
    a.push_de()
    a.pop_ix()                  # IX = BASIC text pointer (preserved for rst30)
    a.push_hl()                 # [dur][period][ch]
    a.pop_bc()                  # BC = duration in 50 Hz frames
    a.pop_de()                  # DE = period
    a.pop_hl()                  # HL = channel word (H=0, L=ch)
    a.ld_h_l()                  # H = channel
    a.ld_a_l()
    a.add_a_a()
    a.ld_l_a()                  # L = 2*ch (tone low register)
    a.ld_a_l()
    a.out_n_a(0xBE)
    a.ld_a_e()
    a.out_n_a(0xBF)             # R(2ch) = period low
    a.inc_l()
    a.ld_a_l()
    a.out_n_a(0xBE)
    a.ld_a_d()
    a.and_n(0x0F)
    a.out_n_a(0xBF)             # R(2ch+1) = period high nibble
    a.ld_a_h()
    a.add_a_n(8)
    a.out_n_a(0xBE)             # select R8+ch
    a.ld_a_n(15)
    a.out_n_a(0xBF)             # volume 15
    a.ld_d_h()                  # D = channel
    a.ld_hl_nn(MIX_TABLE)
    a.ld_a_l()
    a.add_a_d()
    a.ld_l_a()                  # H stays MIX_TABLE high
    a.ld_d_ind_hl()             # D = mixer value for this channel
    a.ld_a_n(7)
    a.out_n_a(0xBE)
    a.ld_a_d()
    a.out_n_a(0xBF)             # R7 = noise off, only chosen tone enabled
    a.ei()
    a.ld_a_b()
    a.or_c()
    a.jr_z("mute")
    a.label("wait_loop")
    a.halt()                    # wait one 50 Hz frame interrupt per tick
    a.dec_bc()
    a.ld_a_b()
    a.or_c()
    a.jr_nz("wait_loop")
    a.label("mute")
    a.xor_a()
    a.ld_a_n(8); a.out_n_a(0xBE); a.xor_a(); a.out_n_a(0xBF)
    a.ld_a_n(9); a.out_n_a(0xBE); a.xor_a(); a.out_n_a(0xBF)
    a.ld_a_n(10); a.out_n_a(0xBE); a.xor_a(); a.out_n_a(0xBF)
    a.push_ix()
    a.pop_de()                  # restore BASIC text pointer
    a.pop_ix()                  # restore original IX
    a.rst30()

    a.label("err0")
    a.pop_ix()
    a.jp_nn(0x078F)             # WHAT?
    a.label("err1")
    a.pop_bc()                  # discard saved channel
    a.pop_ix()
    a.jp_nn(0x078F)
    a.label("err2")
    a.pop_de()                  # discard saved period
    a.pop_bc()                  # discard saved channel
    a.pop_ix()
    a.jp_nn(0x078F)

    # Note period table: MIDI notes 31..95, 12-bit AY tone periods.
    a.at(NOTE_TABLE)
    for midi in range(31, 96):
        tp = note_period(midi)
        a.emit(tp & 0xFF, (tp >> 8) & 0xFF)

    # Mixer values: noise off all, only selected tone A/B/C enabled.
    a.at(MIX_TABLE)
    a.emit(0x3E, 0x3D, 0x3B)

    # --- Block-graphics helpers and COLOR/PLOT/LINE/CIRCLE ---------------
    # Block coordinates: x 0..63 (left-right), y 0..47 (top-bottom); each
    # 64x48 block grid maps into 32x16 character cells (char = 0x80 | mask,
    # bit = (y%3)*2 + (x%2)).
    a.at(0x8E00)
    a.label("plot_prep")
    a.ld_a_c()                  # y
    a.ld_l_a()
    a.add_a_a()
    a.add_a_l()                 # 3*y
    a.ld_e_a()
    a.ld_d_n(0)
    a.ld_hl_nn(Y_TABLE)
    a.add_hl_de()               # HL -> Y table entry
    a.ld_e_ind_hl()             # E = cell offset low
    a.inc_hl()
    a.ld_d_ind_hl()             # D = cell offset high
    a.inc_hl()
    a.ld_a_ind_hl()             # A = bit base (0,2,4)
    a.ld_c_a()
    a.ld_a_b()                  # x
    a.srl_a()                   # A = x>>1 (col), C flag = x&1
    a.ld_b_a()
    a.ld_a_c()                  # bit base (LD keeps C flag)
    a.adc_a_n(0)                # bit index 0..5
    a.ld_l_a()
    a.ld_h_n(MASK_TABLE >> 8)   # mask table is 256-byte aligned
    a.ld_a_ind_hl()             # mask
    a.ld_c_a()
    a.ld_a_e()
    a.add_a_b()                 # offset low + col (<= 511, no carry)
    a.ld_l_a()
    a.ld_a_d()
    a.add_a_n(0x28)             # 0x2800 + offset high
    a.ld_h_a()
    a.ret()

    a.label("plot_set")
    a.call_nn("plot_prep")      # HL = screen address, C = mask
    a.ld_a_ind_hl()
    a.ld_d_a()
    a.and_n(0xC0)
    a.cp_n(0x80)
    a.jr_z("plot_set_ok")
    a.ld_d_n(0x80)              # normalise text char to blank block cell
    a.label("plot_set_ok")
    a.ld_a_d()
    a.or_c()
    a.ld_ind_hl_a()
    a.ret()

    a.label("plot_clr")
    a.call_nn("plot_prep")
    a.ld_a_ind_hl()
    a.ld_d_a()
    a.and_n(0xC0)
    a.cp_n(0x80)
    a.jr_z("plot_clr_ok")
    a.ld_d_n(0x80)
    a.label("plot_clr_ok")
    a.ld_a_c()
    a.cpl()
    a.and_d()
    a.ld_ind_hl_a()
    a.ret()

    a.label("plot_clip")
    a.ld_a_b()                  # x
    a.cp_n(64)
    a.ret_nc()
    a.ld_a_c()                  # y
    a.cp_n(48)
    a.ret_nc()
    a.jp_nn("plot_set")

    # circle_4: plot (cx+dx,cy+dy), (cx+dx,cy-dy), (cx-dx,cy+dy),
    # (cx-dx,cy-dy); dx/dy in frame +4/+5, centre in +24/+22.
    a.label("circle_4")
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        a.ld_a_ix(24)
        if sx > 0: a.add_a_ix(4)
        else: a.sub_ix(4)
        a.ld_b_a()
        a.ld_a_ix(22)
        if sy > 0: a.add_a_ix(5)
        else: a.sub_ix(5)
        a.ld_c_a()
        a.call_nn("plot_clip")
    a.ret()

    # --- COLOR bg,fg (page 4, 0x9000) ------------------------------------
    a.at(COLOR_CMD)
    a.pop_af()
    a.rst8()                    # bg -> HL
    a.ld_a_h()
    a.or_a()
    a.jp_nz("color_err0")
    a.ld_a_l()
    a.cp_n(16)
    a.jp_nc("color_err0")
    a.push_hl()
    a.call_nn(0x0005)           # fg -> HL
    a.ld_a_h()
    a.or_a()
    a.jp_nz("color_err1")
    a.ld_a_l()
    a.cp_n(16)
    a.jp_nc("color_err1")
    a.pop_bc()                  # C = bg
    a.push_ix()
    a.push_de()
    a.pop_ix()                  # IX = BASIC text pointer
    a.ld_a_c()
    a.add_a_a(); a.add_a_a(); a.add_a_a(); a.add_a_a()
    a.or_l()                    # (bg<<4)|fg
    a.ld_d_a()                  # D = primary attr
    a.ld_a_l()
    a.add_a_a(); a.add_a_a(); a.add_a_a(); a.add_a_a()
    a.or_l()                    # (fg<<4)|fg
    a.ld_e_a()                  # E = secondary attr
    a.ld_a_n(1)
    a.out_n_a(0x80)             # colour mode on, 3-band/right-half off
    a.ld_hl_nn(0xE000)
    a.ld_bc_nn(512)
    a.label("color_l1")
    a.ld_ind_hl_d()
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b()
    a.or_c()
    a.jr_nz("color_l1")
    a.ld_hl_nn(0xE200)
    a.ld_bc_nn(512)
    a.label("color_l2")
    a.ld_ind_hl_e()
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b()
    a.or_c()
    a.jr_nz("color_l2")
    a.ld_a_e()
    a.and_n(0x0F)
    a.ld_d_a()                  # tertiary byte = fg (high nibble 0)
    a.ld_hl_nn(0xE400)
    a.ld_bc_nn(512)
    a.label("color_l3")
    a.ld_ind_hl_d()
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b()
    a.or_c()
    a.jr_nz("color_l3")
    a.push_ix()
    a.pop_de()                  # restore BASIC text pointer
    a.pop_ix()
    a.rst30()
    a.label("color_err0")
    a.jp_nn(0x078F)
    a.label("color_err1")
    a.pop_bc()
    a.jp_nn(0x078F)

    # --- PLOT x,y,c (page 5, 0x9400) -------------------------------------
    a.at(PLOT_CMD)
    a.pop_af()
    a.push_ix()                 # save original IX
    a.rst8()                    # x
    a.ld_a_h(); a.or_a(); a.jp_nz("plot_err0")
    a.ld_a_l(); a.cp_n(64); a.jp_nc("plot_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y
    a.ld_a_h(); a.or_a(); a.jp_nz("plot_err1")
    a.ld_a_l(); a.cp_n(48); a.jp_nc("plot_err1")
    a.push_hl()
    a.call_nn(0x0005)           # c
    a.ld_a_h(); a.or_a(); a.jp_nz("plot_err2")
    a.ld_a_l(); a.cp_n(2); a.jp_nc("plot_err2")
    a.ld_a_l(); a.or_a()
    a.push_de(); a.pop_ix()     # IX = BASIC text pointer
    a.jr_z("plot_clear")
    a.pop_de()                  # E = y
    a.pop_bc()                  # C = x
    a.ld_b_c()
    a.ld_c_e()
    a.call_nn("plot_set")
    a.push_ix(); a.pop_de(); a.pop_ix()
    a.rst30()
    a.label("plot_clear")
    a.pop_de()
    a.pop_bc()
    a.ld_b_c()
    a.ld_c_e()
    a.call_nn("plot_clr")
    a.push_ix(); a.pop_de(); a.pop_ix()
    a.rst30()
    a.label("plot_err0")
    a.pop_ix()
    a.jp_nn(0x078F)
    a.label("plot_err1")
    a.pop_bc(); a.pop_ix()
    a.jp_nn(0x078F)
    a.label("plot_err2")
    a.pop_bc(); a.pop_bc(); a.pop_ix()
    a.jp_nn(0x078F)

    # --- LINE x1,y1,x2,y2 (page 6, 0x9800) -------------------------------
    # IX frame: +0 x, +1 y, +2 x2, +3 y2, +4 dx, +5 dy, +6 sx, +7 sy,
    # +8 err, +10 e2; +16 saved IX, +18 saved DE, +20 y2, +22 x2,
    # +24 y1, +26 x1.
    a.at(LINE_CMD)
    a.pop_af()
    a.rst8()                    # x1
    a.ld_a_h(); a.or_a(); a.jp_nz("line_err0")
    a.ld_a_l(); a.cp_n(64); a.jp_nc("line_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y1
    a.ld_a_h(); a.or_a(); a.jp_nz("line_err1")
    a.ld_a_l(); a.cp_n(48); a.jp_nc("line_err1")
    a.push_hl()
    a.call_nn(0x0005)           # x2
    a.ld_a_h(); a.or_a(); a.jp_nz("line_err2")
    a.ld_a_l(); a.cp_n(64); a.jp_nc("line_err2")
    a.push_hl()
    a.call_nn(0x0005)           # y2
    a.ld_a_h(); a.or_a(); a.jp_nz("line_err3")
    a.ld_a_l(); a.cp_n(48); a.jp_nc("line_err3")
    a.push_hl()
    a.push_de()                 # save BASIC text pointer
    a.push_ix()
    a.ld_hl_nn(0xFFF0)
    a.add_hl_sp()
    a.ld_sp_hl()                # allocate 16-byte frame
    a.ld_hl_nn(0)
    a.add_hl_sp()
    a.push_hl()
    a.pop_ix()                  # IX = frame base
    a.ld_a_ix(26); a.ld_ix_a(0) # x = x1
    a.ld_a_ix(24); a.ld_ix_a(1) # y = y1
    a.ld_a_ix(22); a.ld_ix_a(2) # x2
    a.ld_a_ix(20); a.ld_ix_a(3) # y2
    a.ld_a_ix(2)
    a.sub_ix(0)                 # x2-x1
    a.jr_nc("line_dx_pos")
    a.neg()
    a.ld_ix_a(4)
    a.ld_a_n(0xFF); a.ld_ix_a(6)
    a.jr_nn("line_dx_done")
    a.label("line_dx_pos")
    a.ld_ix_a(4)
    a.ld_a_n(1); a.ld_ix_a(6)
    a.label("line_dx_done")
    a.ld_a_ix(3)
    a.sub_ix(1)                 # y2-y1
    a.jr_nc("line_dy_pos")
    a.neg()
    a.ld_ix_a(5)
    a.ld_a_n(0xFF); a.ld_ix_a(7)
    a.jr_nn("line_dy_done")
    a.label("line_dy_pos")
    a.ld_ix_a(5)
    a.ld_a_n(1); a.ld_ix_a(7)
    a.label("line_dy_done")
    a.ld_a_ix(4)
    a.sub_ix(5)
    a.ld_ix_a(8)                # err = dx - dy
    a.label("line_loop")
    a.ld_a_ix(0); a.ld_b_a()
    a.ld_a_ix(1); a.ld_c_a()
    a.call_nn("plot_set")
    a.ld_a_ix(0); a.cp_ix(2)
    a.jr_nz("line_step")
    a.ld_a_ix(1); a.cp_ix(3)
    a.jp_z("line_done")
    a.label("line_step")
    a.ld_a_ix(8)
    a.add_a_a()
    a.ld_ix_a(10)               # e2 = err*2
    a.ld_a_ix(10)
    a.add_a_ix(5)               # e2 + dy
    a.or_a()
    a.jr_z("line_cond2")
    a.bit7_a()
    a.jr_nz("line_cond2")
    a.ld_a_ix(8)
    a.sub_ix(5)
    a.ld_ix_a(8)                # err -= dy
    a.ld_a_ix(0)
    a.add_a_ix(6)
    a.ld_ix_a(0)                # x += sx
    a.label("line_cond2")
    a.ld_a_ix(10)
    a.sub_ix(4)                 # e2 - dx
    a.bit7_a()
    a.jp_z("line_loop")
    a.ld_a_ix(8)
    a.add_a_ix(4)
    a.ld_ix_a(8)                # err += dx
    a.ld_a_ix(1)
    a.add_a_ix(7)
    a.ld_ix_a(1)                # y += sy
    a.jp_nn("line_loop")
    a.label("line_done")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(16); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()                  # restore BASIC text pointer
    a.ld_hl_nn(8); a.add_hl_sp(); a.ld_sp_hl()
    a.rst30()
    a.label("line_err0"); a.jp_nn(0x078F)
    a.label("line_err1"); a.pop_bc(); a.jp_nn(0x078F)
    a.label("line_err2"); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)
    a.label("line_err3"); a.pop_bc(); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)

    # --- CIRCLE x,y,r (page 7, 0x9C00) -----------------------------------
    # IX frame: +0 x, +1 y, +2 d_lo, +3 d_hi, +4 dx, +5 dy;
    # +16 saved IX, +18 saved DE, +20 r, +22 y, +24 x.
    a.at(CIRCLE_CMD)
    a.pop_af()
    a.rst8()                    # x
    a.ld_a_h(); a.or_a(); a.jp_nz("circ_err0")
    a.ld_a_l(); a.cp_n(64); a.jp_nc("circ_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y
    a.ld_a_h(); a.or_a(); a.jp_nz("circ_err1")
    a.ld_a_l(); a.cp_n(48); a.jp_nc("circ_err1")
    a.push_hl()
    a.call_nn(0x0005)           # r
    a.ld_a_h(); a.or_a(); a.jp_nz("circ_err2")
    a.ld_a_l(); a.cp_n(48); a.jp_nc("circ_err2")
    a.push_hl()
    a.push_de()                 # save BASIC text pointer
    a.push_ix()
    a.ld_hl_nn(0xFFF0)
    a.add_hl_sp()
    a.ld_sp_hl()
    a.ld_hl_nn(0)
    a.add_hl_sp()
    a.push_hl()
    a.pop_ix()
    a.xor_a()
    a.ld_ix_a(0)                # x = 0
    a.ld_a_ix(20); a.ld_ix_a(1) # y = r
    a.ld_hl_nn(3)
    a.ld_a_ix(20)
    a.add_a_a()                 # 2r
    a.ld_e_a()
    a.ld_d_n(0)
    a.sbc_hl_de()               # d = 3 - 2r
    a.push_hl()
    a.pop_de()
    a.ld_a_e(); a.ld_ix_a(2)
    a.ld_a_d(); a.ld_ix_a(3)
    a.label("circ_loop")
    a.ld_a_ix(1)
    a.sub_ix(0)                 # y - x
    a.jr_c("circ_done")
    a.ld_a_ix(0); a.ld_ix_a(4)  # dx = x
    a.ld_a_ix(1); a.ld_ix_a(5)  # dy = y
    a.call_nn("circle_4")
    a.ld_a_ix(1); a.ld_ix_a(4)  # dx = y
    a.ld_a_ix(0); a.ld_ix_a(5)  # dy = x
    a.call_nn("circle_4")
    a.ld_a_ix(3)
    a.bit7_a()
    a.jr_nz("circ_dneg")
    # d >= 0: d += 4*(x-y)+10; y--
    a.ld_a_ix(0)
    a.sub_ix(1)
    a.ld_l_a()
    a.ld_h_n(0)
    a.bit7_a()
    a.jr_z("circ_ext_ok")
    a.ld_h_n(0xFF)
    a.label("circ_ext_ok")
    a.add_hl_hl()
    a.add_hl_hl()
    a.ld_de_nn(10)
    a.add_hl_de()
    a.push_hl()
    a.pop_de()
    a.ld_l_ix(2); a.ld_h_ix(3)
    a.add_hl_de()
    a.push_hl(); a.pop_de()
    a.ld_a_e(); a.ld_ix_a(2)
    a.ld_a_d(); a.ld_ix_a(3)
    a.ld_a_ix(1); a.dec_a(); a.ld_ix_a(1)
    a.jr_nn("circ_nextx")
    a.label("circ_dneg")
    # d < 0: d += 4*x + 6
    a.ld_a_ix(0)
    a.add_a_a(); a.add_a_a()
    a.ld_e_a(); a.ld_d_n(0)
    a.ld_l_ix(2); a.ld_h_ix(3)
    a.add_hl_de()
    a.ld_de_nn(6); a.add_hl_de()
    a.push_hl(); a.pop_de()
    a.ld_a_e(); a.ld_ix_a(2)
    a.ld_a_d(); a.ld_ix_a(3)
    a.label("circ_nextx")
    a.ld_a_ix(0); a.inc_a(); a.ld_ix_a(0)
    a.jp_nn("circ_loop")
    a.label("circ_done")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(16); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()                  # restore BASIC text pointer
    a.ld_hl_nn(6); a.add_hl_sp(); a.ld_sp_hl()
    a.rst30()
    a.label("circ_err0"); a.jp_nn(0x078F)
    a.label("circ_err1"); a.pop_bc(); a.jp_nn(0x078F)
    a.label("circ_err2"); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)

    # Block masks and block-coordinate lookup (Y_TABLE = 3 bytes/row).
    a.at(MASK_TABLE)
    a.emit(1, 2, 4, 8, 16, 32, 64, 128)
    a.at(Y_TABLE)
    for y in range(48):
        off = (y // 3) * 32
        a.emit(off & 0xFF, (off >> 8) & 0xFF, (y % 3) * 2)

    a.resolve()
    rom = bytes(a.buf)
    assert len(rom) <= SIZE, len(rom)
    return rom.ljust(SIZE, b"\x00")


def header(rom):
    lines = [
        "// Galaksija 2.0 extension ROM C (8 KB at 0x8000-0x9FFF).",
        "// Generated by tools/make_romc.py - do not edit by hand.",
        "// Cold-boots through the port 0x82 overlay at 0x0000, hooks BASIC",
        "// link 0x2BA9 and implements SOUND/PLAY/COLOR/PLOT/LINE/CIRCLE.",
        "#ifndef GAL_ROMC_H",
        "#define GAL_ROMC_H",
        "static const unsigned char GAL_ROM_C[8192] = {",
    ]
    for off in range(0, len(rom), 16):
        lines.append("    " + ",".join(str(b) for b in rom[off:off + 16]) + ",")
    lines += ["};", "#endif", ""]
    return "\n".join(lines)


def main():
    rom = build()
    with open(OUT_BIN, "wb") as f:
        f.write(rom)
    with open(OUT_HDR, "w") as f:
        f.write(header(rom))
    print("wrote %s (%d bytes)" % (OUT_BIN, len(rom)))
    print("wrote %s" % OUT_HDR)


if __name__ == "__main__":
    main()
