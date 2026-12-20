#!/usr/bin/env python3
"""Build the Galaksija 2.0 extension ROM C (R11/R8).

ROM C is an 8 KB EPROM mapped at 0x8000-0x9FFF. While port 0x82 bit 0 = 1
(reset state) its first 4 KB also overlay ROM A at 0x0000-0x0FFF, so the Z80
reset vector enters ROM C's cold-start code.  That code reveals the untouched
ROM A, performs the normal Galaksija boot, initialises ROM B, redirects the
BASIC command link at RAM 0x2BA9 to ROM C and enters BASIC.  Cold boot also
sets port 0x80 = 1 and initialises the video attribute/bitmap RAM defaults so
ordinary SRAM works on real hardware without power-on clearing.  Commands:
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
DSAVE_CMD = 0x8420
DLOAD_CMD = 0x8424
DIR_CMD = 0x8428
ERASE_CMD = 0x842C
HIRES_CMD = 0x8430
PIXEL_CMD = 0x8434
DISK_CODE = 0x8440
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
    def ld_e_c(self): self.emit(0x59)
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
    def and_ind_hl(self): self.emit(0xA6)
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
    def sla_e(self): self.emit(0xCB, 0x23)
    def rl_d(self): self.emit(0xCB, 0x12)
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
    # additional instructions for R9/R11 storage commands
    def scf(self): self.emit(0x37)
    def ret_z(self): self.emit(0xC8)
    def ret_nz(self): self.emit(0xC0)
    def ret_c(self): self.emit(0xD8)
    def inc_de(self): self.emit(0x13)
    def inc_b(self): self.emit(0x04)
    def dec_b(self): self.emit(0x05)
    def dec_d(self): self.emit(0x15)
    def inc_c(self): self.emit(0x0C)
    def ld_b_n(self, n): self.emit(0x06, n)
    def ld_c_n(self, n): self.emit(0x0E, n)
    def ld_a_ind_de(self): self.emit(0x1A)
    def ld_ind_de_a(self): self.emit(0x12)
    def ld_hl_ind_nn(self, nn): self.emit(0x2A, nn & 0xFF, nn >> 8)
    def ld_de_ind_nn(self, nn): self.emit(0xED, 0x5B, nn & 0xFF, nn >> 8)
    def ld_ix_l(self, d): self.emit(0xDD, 0x75, d)
    def ld_ix_h(self, d): self.emit(0xDD, 0x74, d)
    def ld_ix_n(self, d, n): self.emit(0xDD, 0x36, d, n)
    def ld_e_ix(self, d): self.emit(0xDD, 0x5E, d)
    def ld_d_ix(self, d): self.emit(0xDD, 0x56, d)
    def ld_c_ix(self, d): self.emit(0xDD, 0x4E, d)
    def ld_b_ix(self, d): self.emit(0xDD, 0x46, d)
    def ld_ix_b(self, d): self.emit(0xDD, 0x70, d)
    def ld_ix_c(self, d): self.emit(0xDD, 0x71, d)
    def ld_ix_e(self, d): self.emit(0xDD, 0x73, d)
    def ld_ix_d(self, d): self.emit(0xDD, 0x72, d)
    def push_bc(self): self.emit(0xC5)
    def push_af(self): self.emit(0xF5)
    def djnz(self, target):
        self.emit(0x10); self.rel(target)
    def rst20(self): self.emit(0xE7)
    def ex_de_hl(self): self.emit(0xEB)
    def and_a(self): self.emit(0xA7)
    def rra(self): self.emit(0x1F)
    def srl_h(self): self.emit(0xCB, 0x3C)
    def rr_l(self): self.emit(0xCB, 0x1D)
    def inc_ix(self): self.emit(0xDD, 0x23)
    def dec_ix(self): self.emit(0xDD, 0x2B)
    def ld_e_h(self): self.emit(0x5C)
    def ld_a_ind_ix(self, d): self.emit(0xDD, 0x7E, d)
    def cp_ind_hl(self): self.emit(0xBE)
    def cp_b(self): self.emit(0xB8)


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
    a.call_nn("video_init")     # set port 0x80=1, clear attrs/bitmap RAM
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
    for kw, page, off in ((b"SOUND", 1, 0x00), (b"PLAY", 2, 0x00),
                          (b"COLOR", 4, 0x00), (b"PLOT", 5, 0x00),
                          (b"LINE", 6, 0x00), (b"CIRCLE", 7, 0x00),
                          (b"HIRES", 1, 0x30), (b"PIXEL", 1, 0x34),
                          (b"DSAVE", 1, 0x20), (b"DLOAD", 1, 0x24),
                          (b"DIR", 1, 0x28), (b"ERASE", 1, 0x2C)):
        a.emit(*kw)
        a.emit(0xA0 | page, off)   # $A0|page,off -> 0x8000 + page*0x400 + off
    a.emit(0xA0, ROMC_MISS & 0xFF)  # fallback -> romc_miss (page 0)

    # --- Cold-boot video RAM defaults (real SRAM has no reset values) ----
    a.at(0x8200)
    a.label("video_init")
    a.ld_a_n(1)
    a.out_n_a(0x80)             # colour text mode, 3-band/right-half/bitmap off
    a.ld_hl_nn(0xE000); a.ld_bc_nn(512); a.ld_d_n(0x0F)
    a.call_nn("vfill")          # primary attributes = 0x0F
    a.ld_hl_nn(0xE200); a.ld_bc_nn(512); a.ld_d_n(0xFF)
    a.call_nn("vfill")          # secondary attributes = 0xFF
    a.ld_hl_nn(0xE400); a.ld_bc_nn(512); a.ld_d_n(0x0F)
    a.call_nn("vfill")          # tertiary attributes = 0x0F
    a.ld_hl_nn(0xE600); a.ld_bc_nn(6656); a.ld_d_n(0x00)
    a.call_nn("vfill")          # bitmap RAM = all background
    a.ret()
    a.label("vfill")
    a.ld_ind_hl_d()
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b(); a.or_c()
    a.jr_nz("vfill")
    a.ret()

    # --- SOUND reg,data (Galaxy Plus compatible raw YM2149 write) --------
    a.at(SOUND_CMD)
    a.rst8()                    # EVALNUM reg -> HL
    a.ld_a_l()
    a.out_n_a(0xBE)
    a.call_nn(0x0005)           # expect ',' then EVALNUM data -> HL
    a.ld_a_l()
    a.out_n_a(0xBF)
    a.rst30()

    # --- R9/R11 Flash-disk storage command stubs (page 1) ----------------
    a.at(DSAVE_CMD); a.jp_nn("dsave_cmd")
    a.at(DLOAD_CMD); a.jp_nn("dload_cmd")
    a.at(DIR_CMD);   a.jp_nn("dir_cmd")
    a.at(ERASE_CMD); a.jp_nn("erase_cmd")
    a.at(HIRES_CMD); a.jp_nn("hires_cmd")
    a.at(PIXEL_CMD); a.jp_nn("pixel_cmd")

    # Shared storage frame (32 bytes allocated below saved IX/DE):
    #   +0..7   parsed uppercase space-padded filename (8 B)
    #   +8..23  directory entry buffer (16 B):
    #             +8..15 name, +16 flags, +17 rsv, +18..19 load,
    #             +20..21 len, +22..23 start_sec
    #   +24     current slot index (0..31)
    #   +25     scratch
    #   +26..27 next_sec (uint16 LE)
    #   +28..29 len / temp word (uint16 LE)
    #   +30     free_slot (0..31 or 0xFF)
    #   +31     temp
    #   +32..33 saved IX
    #   +34..35 saved DE (BASIC text pointer)
    a.at(DISK_CODE)

    a.label("disk_enter")
    a.pop_hl()                  # HL = return address inside caller
    a.push_de()
    a.push_ix()
    a.ex_de_hl()                # DE = return address
    a.ld_hl_nn(0xFFE0)
    a.add_hl_sp()
    a.ld_sp_hl()                # allocate 32-byte frame
    a.push_hl()
    a.pop_ix()                  # IX = frame base
    a.ex_de_hl()
    a.jp_hl()

    a.label("disk_leave")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(32); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()
    a.rst30()

    a.label("disk_fail")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(32); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()
    a.jp_nn(0x078F)             # WHAT?

    # disk_seek_slot: A = slot 0..31 -> seeks (sec=slot>>4, off=(slot&15)<<4)
    a.label("disk_seek_slot")
    a.push_af()
    a.xor_a()
    a.out_n_a(0x87)             # SEC_H = 0
    a.pop_af()
    a.push_af()
    a.srl_a(); a.srl_a(); a.srl_a(); a.srl_a()
    a.out_n_a(0x86)             # SEC_L = slot >> 4
    a.pop_af()
    a.and_n(0x0F)
    a.add_a_a(); a.add_a_a(); a.add_a_a(); a.add_a_a()
    a.out_n_a(0x85)             # OFFSET = (slot & 15) << 4
    a.ret()

    # disk_seek_sec: DE = sector -> seeks (sec=DE, off=0)
    a.label("disk_seek_sec")
    a.xor_a()
    a.out_n_a(0x85)             # OFFSET = 0
    a.ld_a_e(); a.out_n_a(0x86) # SEC_L
    a.ld_a_d(); a.out_n_a(0x87) # SEC_H
    a.ret()

    # disk_read_dir: A = slot -> reads 16 bytes into IX+8..23
    a.label("disk_read_dir")
    a.call_nn("disk_seek_slot")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(8); a.add_hl_de()
    a.ld_b_n(16)
    a.label("drd_lp")
    a.in_a_n(0x84)
    a.ld_ind_hl_a()
    a.inc_hl()
    a.djnz("drd_lp")
    a.ret()

    # disk_write_dir: A = slot -> writes 16 bytes from IX+8..23
    a.label("disk_write_dir")
    a.call_nn("disk_seek_slot")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(8); a.add_hl_de()
    a.ld_b_n(16)
    a.label("dwd_lp")
    a.ld_a_ind_hl()
    a.out_n_a(0x84)
    a.inc_hl()
    a.djnz("dwd_lp")
    a.ret()

    # disk_name_eq: compare IX+0..7 with IX+8..15; Z=1 if match
    a.label("disk_name_eq")
    a.push_ix(); a.pop_hl()     # HL = IX+0
    a.push_de()
    a.push_hl(); a.pop_de()
    a.ld_bc_nn(8); a.emit(0x09) # ADD HL,BC -> HL = IX+8
    a.ld_b_n(8)
    a.label("dne_lp")
    a.ld_a_ind_de()
    a.cp_ind_hl()
    a.jr_nz("dne_no")
    a.inc_de(); a.inc_hl()
    a.djnz("dne_lp")
    a.pop_de()
    a.xor_a()                   # Z = 1
    a.ret()
    a.label("dne_no")
    a.pop_de()
    a.ld_a_n(1); a.or_a()       # Z = 0
    a.ret()

    # disk_parse_name: reads quoted 1-8 char name from saved DE (IX+34..35)
    # into IX+0..7 (uppercased, space-padded), updates IX+34..35. CF=1 on err.
    a.label("disk_parse_name")
    a.ld_l_ix(34); a.ld_h_ix(35)
    a.ex_de_hl()                # DE = BASIC text pointer
    a.label("dpn_sp")
    a.ld_a_ind_de()
    a.cp_n(0x20)
    a.jr_nz("dpn_q")
    a.inc_de()
    a.jr_nn("dpn_sp")
    a.label("dpn_q")
    a.cp_n(0x22)                # '"'
    a.jr_nz("dpn_err")
    a.inc_de()
    # pre-fill IX+0..7 with spaces
    a.push_ix(); a.pop_hl()
    a.ld_b_n(8)
    a.label("dpn_fill")
    a.ld_a_n(0x20); a.ld_ind_hl_a(); a.inc_hl()
    a.djnz("dpn_fill")
    a.push_ix(); a.pop_hl()
    a.ld_c_n(0)                 # char count
    a.label("dpn_lp")
    a.ld_a_ind_de()
    a.cp_n(0x22)
    a.jr_z("dpn_end")
    a.cp_n(0x20)
    a.jr_c("dpn_err")           # reject CR / control chars
    a.ld_b_a()
    a.ld_a_c()
    a.cp_n(8)
    a.jr_nc("dpn_err")          # > 8 chars
    a.ld_a_b()
    a.cp_n(0x61)                # 'a'
    a.jr_c("dpn_up")
    a.cp_n(0x7B)                # 'z'+1
    a.jr_nc("dpn_up")
    a.and_n(0xDF)               # fold to uppercase
    a.label("dpn_up")
    a.ld_ind_hl_a()
    a.inc_hl(); a.inc_de(); a.inc_c()
    a.jr_nn("dpn_lp")
    a.label("dpn_end")
    a.ld_a_c(); a.or_a()
    a.jr_z("dpn_err")           # empty name
    a.inc_de()                  # skip closing '"'
    a.ex_de_hl()
    a.ld_ix_l(34); a.ld_ix_h(35)
    a.or_a()                    # CF = 0
    a.ret()
    a.label("dpn_err")
    a.scf()
    a.ret()

    # disk_find_name: returns CF=0, A=slot if active match found; else CF=1
    a.label("disk_find_name")
    a.xor_a()
    a.label("dfn_lp")
    a.ld_ix_a(24)
    a.call_nn("disk_read_dir")
    a.ld_a_ix(16)
    a.cp_n(0x01)
    a.jr_nz("dfn_next")
    a.call_nn("disk_name_eq")
    a.jr_nz("dfn_next")
    a.ld_a_ix(24)
    a.or_a()                    # CF = 0
    a.ret()
    a.label("dfn_next")
    a.ld_a_ix(24)
    a.inc_a()
    a.cp_n(32)
    a.jr_c("dfn_lp")
    a.scf()
    a.ret()

    # disk_cap_secs: returns HL = disk capacity in 256-byte sectors
    a.label("disk_cap_secs")
    a.in_a_n(0x88)
    a.srl_a(); a.srl_a(); a.srl_a(); a.srl_a()
    a.and_n(0x0F)
    a.ld_b_a()
    a.ld_hl_nn(256)             # cap 0 = 256 sectors (64 KB)
    a.ld_a_b(); a.or_a()
    a.ret_z()
    a.label("dcs_lp")
    a.add_hl_hl()
    a.djnz("dcs_lp")
    a.ret()

    # disk_print_dec: prints unsigned 16-bit HL via RST $20
    a.label("disk_print_dec")
    a.ld_c_n(0)                 # printed-nonzero flag
    for div in (10000, 1000, 100, 10):
        a.ld_de_nn(div)
        a.call_nn("dpd_dig")
    a.ld_a_l()
    a.add_a_n(0x30)
    a.rst20()
    a.ret()
    a.label("dpd_dig")
    a.ld_b_n(0xFF)
    a.label("dpd_sub")
    a.inc_b()
    a.or_a()
    a.sbc_hl_de()
    a.jr_nc("dpd_sub")
    a.add_hl_de()
    a.ld_a_b()
    a.or_c()
    a.ret_z()
    a.ld_c_n(1)
    a.ld_a_b()
    a.add_a_n(0x30)
    a.rst20()
    a.ret()

    # --- DSAVE "NAME" -----------------------------------------------------
    a.label("dsave_cmd")
    a.call_nn("disk_enter")
    a.call_nn("disk_parse_name")
    a.jp_c("disk_fail")
    # len = (0x2C38) - 0x2C36; validate 0 < len and (0x2C38) <= (0x2A6A)
    a.ld_hl_ind_nn(0x2A6A)      # HL = RAMTOP
    a.ld_de_ind_nn(0x2C38)      # DE = end
    a.or_a(); a.sbc_hl_de()
    a.jp_c("disk_fail")
    a.ex_de_hl()                # HL = end
    a.ld_de_nn(0x2C36)
    a.or_a(); a.sbc_hl_de()     # HL = len
    a.jp_c("disk_fail")
    a.ld_a_h(); a.or_l()
    a.jp_z("disk_fail")
    a.ld_ix_l(28); a.ld_ix_h(29)

    # remove existing entry with the same name (if any)
    a.call_nn("disk_find_name")
    a.jr_c("ds_no_dup")
    a.ld_ix_n(8, 0xFF)
    a.ld_ix_n(16, 0x00)
    a.call_nn("disk_write_dir")
    a.label("ds_no_dup")

    # scan directory for free_slot (IX+30) and next_sec (IX+26..27)
    a.ld_ix_n(30, 0xFF)
    a.ld_ix_n(26, 2); a.ld_ix_n(27, 0)
    a.xor_a()
    a.label("ds_scan")
    a.ld_ix_a(24)
    a.call_nn("disk_read_dir")
    a.ld_a_ix(16)
    a.cp_n(0x01)
    a.jr_z("ds_used")
    a.ld_a_ix(30)
    a.cp_n(0xFF)
    a.jr_nz("ds_next")
    a.ld_a_ix(24); a.ld_ix_a(30)
    a.jr_nn("ds_next")
    a.label("ds_used")
    # end_sec = start_sec + ((len + 255) >> 8)
    a.ld_l_ix(20); a.ld_h_ix(21)
    a.ld_de_nn(255); a.add_hl_de()
    a.ld_e_h(); a.ld_d_n(0)     # DE = ceil(len/256)
    a.ld_l_ix(22); a.ld_h_ix(23)
    a.add_hl_de()               # HL = end_sec
    a.ld_e_ix(26); a.ld_d_ix(27)
    a.push_hl()
    a.or_a(); a.sbc_hl_de()
    a.pop_hl()
    a.jr_c("ds_next")
    a.ld_ix_l(26); a.ld_ix_h(27)
    a.label("ds_next")
    a.ld_a_ix(24); a.inc_a()
    a.cp_n(32)
    a.jr_c("ds_scan")

    # check free_slot exists and next_sec + ceil(len/256) <= cap
    a.ld_a_ix(30); a.cp_n(0xFF)
    a.jp_z("disk_fail")
    a.ld_l_ix(28); a.ld_h_ix(29)
    a.ld_de_nn(255); a.add_hl_de()
    a.ld_e_h(); a.ld_d_n(0)
    a.ld_l_ix(26); a.ld_h_ix(27)
    a.add_hl_de()               # HL = end_sec needed
    a.ex_de_hl()                # DE = end_sec needed
    a.call_nn("disk_cap_secs")  # HL = cap
    a.or_a(); a.sbc_hl_de()
    a.jp_c("disk_fail")

    # stream program bytes from 0x2C36 to next_sec
    a.ld_e_ix(26); a.ld_d_ix(27)
    a.call_nn("disk_seek_sec")
    a.ld_hl_nn(0x2C36)
    a.ld_c_ix(28); a.ld_b_ix(29)
    a.label("ds_wr")
    a.ld_a_ind_hl()
    a.out_n_a(0x84)
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b(); a.or_c()
    a.jr_nz("ds_wr")

    # build and write 16-byte directory entry into free_slot
    a.ld_b_n(8)
    a.push_ix(); a.pop_hl()
    a.label("ds_cpn")
    a.ld_a_ind_hl()
    a.push_hl()
    a.ld_de_nn(8); a.add_hl_de()
    a.ld_ind_hl_a()
    a.pop_hl(); a.inc_hl()
    a.djnz("ds_cpn")
    a.ld_ix_n(16, 0x01)         # flags = active BASIC program
    a.ld_ix_n(17, 0x00)         # reserved
    a.ld_ix_n(18, 0x36); a.ld_ix_n(19, 0x2C)  # load = 0x2C36
    a.ld_a_ix(28); a.ld_ix_a(20)
    a.ld_a_ix(29); a.ld_ix_a(21)
    a.ld_a_ix(26); a.ld_ix_a(22)
    a.ld_a_ix(27); a.ld_ix_a(23)
    a.ld_a_ix(30)
    a.call_nn("disk_write_dir")
    a.ld_a_n(0x02); a.out_n_a(0x88)  # COMMIT
    a.jp_nn("disk_leave")

    # --- DLOAD "NAME" -----------------------------------------------------
    a.label("dload_cmd")
    a.call_nn("disk_enter")
    a.call_nn("disk_parse_name")
    a.jp_c("disk_fail")
    a.call_nn("disk_find_name")
    a.jp_c("disk_fail")
    # verify load_addr == 0x2C36
    a.ld_a_ix(18); a.cp_n(0x36); a.jp_nz("disk_fail")
    a.ld_a_ix(19); a.cp_n(0x2C); a.jp_nz("disk_fail")
    # verify 0 < len and 0x2C36 + len <= RAMTOP
    a.ld_l_ix(20); a.ld_h_ix(21)
    a.ld_a_h(); a.or_l(); a.jp_z("disk_fail")
    a.ld_de_nn(0x2C36); a.add_hl_de()
    a.jp_c("disk_fail")
    a.ex_de_hl()                # DE = end addr
    a.ld_hl_ind_nn(0x2A6A)      # HL = RAMTOP
    a.or_a(); a.sbc_hl_de()
    a.jp_c("disk_fail")
    # stream bytes from start_sec into 0x2C36
    a.ld_e_ix(22); a.ld_d_ix(23)
    a.call_nn("disk_seek_sec")
    a.ld_hl_nn(0x2C36)
    a.ld_c_ix(20); a.ld_b_ix(21)
    a.label("dl_rd")
    a.in_a_n(0x84)
    a.ld_ind_hl_a()
    a.inc_hl()
    a.dec_bc()
    a.ld_a_b(); a.or_c()
    a.jr_nz("dl_rd")
    a.jp_nn("disk_leave")

    # --- DIR --------------------------------------------------------------
    a.label("dir_cmd")
    a.call_nn("disk_enter")
    a.xor_a()
    a.label("dir_lp")
    a.ld_ix_a(24)
    a.call_nn("disk_read_dir")
    a.ld_a_ix(16)
    a.cp_n(0x01)
    a.jr_nz("dir_next")
    # print 8-char name
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(8); a.add_hl_de()
    a.ld_b_n(8)
    a.label("dir_nm")
    a.ld_a_ind_hl()
    a.rst20()
    a.inc_hl()
    a.djnz("dir_nm")
    a.ld_a_n(0x20); a.rst20()
    a.ld_l_ix(20); a.ld_h_ix(21)
    a.call_nn("disk_print_dec")
    a.ld_a_n(0x0D); a.rst20()
    a.label("dir_next")
    a.ld_a_ix(24); a.inc_a()
    a.cp_n(32)
    a.jr_c("dir_lp")
    a.jp_nn("disk_leave")

    # --- ERASE "NAME" -----------------------------------------------------
    a.label("erase_cmd")
    a.call_nn("disk_enter")
    a.call_nn("disk_parse_name")
    a.jp_c("disk_fail")
    a.call_nn("disk_find_name")
    a.jp_c("disk_fail")
    a.ld_ix_n(8, 0xFF)
    a.ld_ix_n(16, 0x00)
    a.call_nn("disk_write_dir")
    a.ld_a_n(0x02); a.out_n_a(0x88)  # COMMIT
    a.jp_nn("disk_leave")

    # --- PLAY channel,note,duration --------------------------------------
    a.at(PLAY_CMD)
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
    a.in_a_n(0x80)
    a.and_n(0x08)               # preserve hi-res bitmap bit 3
    a.or_n(0x01)                # colour on, 3-band/right-half off
    a.out_n_a(0x80)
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

    # --- HIRES on/off (page 1 stub, code in page 4 free space) -----------
    a.label("hires_cmd")
    a.rst8()                    # 0/1 -> HL
    a.ld_a_h()
    a.or_a()
    a.jp_nz("hires_err")
    a.ld_a_l()
    a.cp_n(2)
    a.jp_nc("hires_err")
    a.or_a()
    a.jr_z("hires_off")
    a.ld_a_n(9)                 # colour + hi-res bitmap mode
    a.jr_nn("hires_out")
    a.label("hires_off")
    a.ld_a_n(1)                 # colour text mode
    a.label("hires_out")
    a.out_n_a(0x80)
    a.rst30()
    a.label("hires_err")
    a.jp_nn(0x078F)

    # --- PIXEL x,y,c (hi-res bitmap pixel, also PLOT in bitmap mode) ------
    a.label("pixel_cmd")
    a.label("pixel_parse")
    a.push_ix()
    a.rst8()                    # x 0..255
    a.ld_a_h()
    a.or_a()
    a.jp_nz("pixel_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y 0..207
    a.ld_a_h()
    a.or_a()
    a.jp_nz("pixel_err1")
    a.ld_a_l()
    a.cp_n(208)
    a.jp_nc("pixel_err1")
    a.push_hl()
    a.call_nn(0x0005)           # c 0/1
    a.ld_a_h()
    a.or_a()
    a.jp_nz("pixel_err2")
    a.ld_a_l()
    a.cp_n(2)
    a.jp_nc("pixel_err2")
    a.ld_a_l()
    a.or_a()
    a.push_de(); a.pop_ix()     # IX = BASIC text pointer
    a.jr_z("pixel_clear")
    a.pop_de()
    a.pop_bc()
    a.ld_b_c()
    a.ld_c_e()
    a.call_nn("hr_set")
    a.push_ix(); a.pop_de(); a.pop_ix()
    a.rst30()
    a.label("pixel_clear")
    a.pop_de()
    a.pop_bc()
    a.ld_b_c()
    a.ld_c_e()
    a.call_nn("hr_clr")
    a.push_ix(); a.pop_de(); a.pop_ix()
    a.rst30()
    a.label("pixel_err0")
    a.pop_ix()
    a.jp_nn(0x078F)
    a.label("pixel_err1")
    a.pop_bc(); a.pop_ix()
    a.jp_nn(0x078F)
    a.label("pixel_err2")
    a.pop_bc(); a.pop_bc(); a.pop_ix()
    a.jp_nn(0x078F)

    # hi-res bitmap byte address/mask helpers: input B=x, C=y.
    a.label("hr_addr")
    a.ld_a_b()
    a.srl_a(); a.srl_a(); a.srl_a()   # x>>3
    a.ld_e_a()
    a.ld_d_n(0)
    a.ld_hl_nn(0xE600)
    a.add_hl_de()
    a.ld_e_c()                  # y
    a.ld_d_n(0)
    for _ in range(5):
        a.sla_e()
        a.rl_d()                # DE = y*32
    a.add_hl_de()
    a.push_hl()                 # save address
    a.ld_a_b()
    a.and_n(7)
    a.ld_e_a()
    a.ld_d_n(0)
    a.ld_hl_nn("hr_masks")
    a.add_hl_de()
    a.ld_a_ind_hl()             # A = pixel bit mask
    a.pop_hl()                  # HL = bitmap address
    a.ret()

    a.label("hr_set")
    a.call_nn("hr_addr")
    a.or_ind_hl()
    a.ld_ind_hl_a()
    a.ret()

    a.label("hr_clr")
    a.call_nn("hr_addr")
    a.cpl()
    a.and_ind_hl()
    a.ld_ind_hl_a()
    a.ret()

    a.label("hr_masks")
    a.emit(0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01)

    # --- PLOT x,y,c (page 5, 0x9400) -------------------------------------
    a.at(PLOT_CMD)
    a.in_a_n(0x80)
    a.and_n(0x08)
    a.jp_nz("pixel_parse")      # bitmap mode: PLOT = hi-res PIXEL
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
    a.in_a_n(0x80)
    a.and_n(0x08)
    a.jp_nz("hline_cmd")        # bitmap mode: hi-res pixel LINE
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

    # --- Hi-res LINE/CIRCLE handlers (page 4 free space before page 7) ---
    a.label("hline_cmd")
    a.rst8()                    # x1 0..255
    a.ld_a_h(); a.or_a(); a.jp_nz("hline_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y1 0..207
    a.ld_a_h(); a.or_a(); a.jp_nz("hline_err1")
    a.ld_a_l(); a.cp_n(208); a.jp_nc("hline_err1")
    a.push_hl()
    a.call_nn(0x0005)           # x2 0..255
    a.ld_a_h(); a.or_a(); a.jp_nz("hline_err2")
    a.push_hl()
    a.call_nn(0x0005)           # y2 0..207
    a.ld_a_h(); a.or_a(); a.jp_nz("hline_err3")
    a.ld_a_l(); a.cp_n(208); a.jp_nc("hline_err3")
    a.push_hl()
    a.push_de()
    a.push_ix()
    a.ld_hl_nn(0xFFF0)
    a.add_hl_sp()
    a.ld_sp_hl()
    a.ld_hl_nn(0)
    a.add_hl_sp()
    a.push_hl()
    a.pop_ix()
    a.ld_a_ix(26); a.ld_ix_a(0)   # x = x1
    a.ld_a_ix(24); a.ld_ix_a(1)   # y = y1
    a.ld_a_ix(22); a.ld_ix_a(2)   # x2
    a.ld_a_ix(20); a.ld_ix_a(3)   # y2
    # frame: +4 sx, +5 sy, +8/+9 dx, +10/+11 dy, +12/+13 err, +14/+15 e2
    # 16-bit dx/dy/err/e2 so full-screen diagonals do not overflow.
    a.ld_a_ix(2)
    a.sub_ix(0)
    a.jr_nc("hline_dx_pos")
    a.neg()
    a.ld_ix_a(8)
    a.ld_ix_n(9, 0)
    a.ld_ix_n(4, 0xFF)
    a.jr_nn("hline_dx_done")
    a.label("hline_dx_pos")
    a.ld_ix_a(8)
    a.ld_ix_n(9, 0)
    a.ld_ix_n(4, 1)
    a.label("hline_dx_done")
    a.ld_a_ix(3)
    a.sub_ix(1)
    a.jr_nc("hline_dy_pos")
    a.neg()
    a.ld_ix_a(10)
    a.ld_ix_n(11, 0)
    a.ld_ix_n(5, 0xFF)
    a.jr_nn("hline_dy_done")
    a.label("hline_dy_pos")
    a.ld_ix_a(10)
    a.ld_ix_n(11, 0)
    a.ld_ix_n(5, 1)
    a.label("hline_dy_done")
    a.ld_l_ix(8); a.ld_h_ix(9)     # HL = dx
    a.ld_e_ix(10); a.ld_d_ix(11)   # DE = dy
    a.or_a()
    a.sbc_hl_de()                  # err = dx - dy
    a.ld_ix_l(12); a.ld_ix_h(13)
    a.label("hline_loop")
    a.ld_a_ix(0); a.ld_b_a()
    a.ld_a_ix(1); a.ld_c_a()
    a.call_nn("hr_set")
    a.ld_a_ix(0); a.cp_ix(2)
    a.jr_nz("hline_step")
    a.ld_a_ix(1); a.cp_ix(3)
    a.jp_z("hline_done")
    a.label("hline_step")
    a.ld_l_ix(12); a.ld_h_ix(13)   # err
    a.add_hl_hl()
    a.ld_ix_l(14); a.ld_ix_h(15)   # e2 = 2*err
    a.ld_e_ix(10); a.ld_d_ix(11)   # dy
    a.add_hl_de()                  # HL = e2 + dy
    a.bit7_h()
    a.jr_nz("hline_cond2")         # negative -> not > 0
    a.ld_a_h()
    a.or_l()
    a.jr_z("hline_cond2")          # zero -> not > 0
    a.ld_l_ix(12); a.ld_h_ix(13)   # err -= dy
    a.ld_e_ix(10); a.ld_d_ix(11)
    a.or_a()
    a.sbc_hl_de()
    a.ld_ix_l(12); a.ld_ix_h(13)
    a.ld_a_ix(0)
    a.add_a_ix(4)                  # x += sx
    a.ld_ix_a(0)
    a.label("hline_cond2")
    a.ld_l_ix(14); a.ld_h_ix(15)   # e2
    a.ld_e_ix(8); a.ld_d_ix(9)     # dx
    a.or_a()
    a.sbc_hl_de()                  # HL = e2 - dx
    a.bit7_h()
    a.jr_z("hline_loop")           # >= 0 -> no y step
    a.ld_l_ix(12); a.ld_h_ix(13)   # err += dx
    a.ld_e_ix(8); a.ld_d_ix(9)
    a.add_hl_de()
    a.ld_ix_l(12); a.ld_ix_h(13)
    a.ld_a_ix(1)
    a.add_a_ix(5)                  # y += sy
    a.ld_ix_a(1)
    a.jp_nn("hline_loop")
    a.label("hline_done")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(16); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()
    a.ld_hl_nn(8); a.add_hl_sp(); a.ld_sp_hl()
    a.rst30()
    a.label("hline_err0"); a.jp_nn(0x078F)
    a.label("hline_err1"); a.pop_bc(); a.jp_nn(0x078F)
    a.label("hline_err2"); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)
    a.label("hline_err3"); a.pop_bc(); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)

    a.label("hcirc_cmd")
    a.rst8()                    # x 0..255
    a.ld_a_h(); a.or_a(); a.jp_nz("hcirc_err0")
    a.push_hl()
    a.call_nn(0x0005)           # y 0..207
    a.ld_a_h(); a.or_a(); a.jp_nz("hcirc_err1")
    a.ld_a_l(); a.cp_n(208); a.jp_nc("hcirc_err1")
    a.push_hl()
    a.call_nn(0x0005)           # r 0..207
    a.ld_a_h(); a.or_a(); a.jp_nz("hcirc_err2")
    a.ld_a_l(); a.cp_n(208); a.jp_nc("hcirc_err2")
    a.push_hl()
    a.push_de()
    a.push_ix()
    a.ld_hl_nn(0xFFF0)
    a.add_hl_sp()
    a.ld_sp_hl()
    a.ld_hl_nn(0)
    a.add_hl_sp()
    a.push_hl()
    a.pop_ix()
    a.xor_a()
    a.ld_ix_a(0)
    a.ld_a_ix(20); a.ld_ix_a(1)
    a.ld_hl_nn(3)
    a.ld_a_ix(20)
    a.add_a_a()
    a.ld_e_a()
    a.ld_d_n(0)
    a.sbc_hl_de()
    a.push_hl()
    a.pop_de()
    a.ld_a_e(); a.ld_ix_a(2)
    a.ld_a_d(); a.ld_ix_a(3)
    a.label("hcirc_loop")
    a.ld_a_ix(1)
    a.sub_ix(0)
    a.jr_c("hcirc_done")
    a.ld_a_ix(0); a.ld_ix_a(4)
    a.ld_a_ix(1); a.ld_ix_a(5)
    a.call_nn("hcircle_4")
    a.ld_a_ix(1); a.ld_ix_a(4)
    a.ld_a_ix(0); a.ld_ix_a(5)
    a.call_nn("hcircle_4")
    a.ld_a_ix(3)
    a.bit7_a()
    a.jr_nz("hcirc_dneg")
    a.ld_a_ix(0)
    a.sub_ix(1)
    a.ld_l_a()
    a.ld_h_n(0)
    a.bit7_a()
    a.jr_z("hcirc_ext_ok")
    a.ld_h_n(0xFF)
    a.label("hcirc_ext_ok")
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
    a.jr_nn("hcirc_nextx")
    a.label("hcirc_dneg")
    a.ld_a_ix(0)
    a.add_a_a(); a.add_a_a()
    a.ld_e_a(); a.ld_d_n(0)
    a.ld_l_ix(2); a.ld_h_ix(3)
    a.add_hl_de()
    a.ld_de_nn(6); a.add_hl_de()
    a.push_hl(); a.pop_de()
    a.ld_a_e(); a.ld_ix_a(2)
    a.ld_a_d(); a.ld_ix_a(3)
    a.label("hcirc_nextx")
    a.ld_a_ix(0); a.inc_a(); a.ld_ix_a(0)
    a.jp_nn("hcirc_loop")
    a.label("hcirc_done")
    a.push_ix(); a.pop_hl()
    a.ld_de_nn(16); a.add_hl_de(); a.ld_sp_hl()
    a.pop_ix()
    a.pop_de()
    a.ld_hl_nn(6); a.add_hl_sp(); a.ld_sp_hl()
    a.rst30()
    a.label("hcirc_err0"); a.jp_nn(0x078F)
    a.label("hcirc_err1"); a.pop_bc(); a.jp_nn(0x078F)
    a.label("hcirc_err2"); a.pop_bc(); a.pop_bc(); a.jp_nn(0x078F)

    # hcircle_4: clipped hi-res circle quadrant points (dx/dy in +4/+5,
    # centre in +24/+22); unsigned 8-bit x/y range checks with carry/borrow.
    a.label("hcircle_4")
    for idx, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1))):
        skip = "hc4_skip_%d" % idx
        a.ld_a_ix(24)
        if sx > 0:
            a.add_a_ix(4)
            a.jr_c(skip)
        else:
            a.sub_ix(4)
            a.jr_c(skip)
        a.ld_b_a()
        a.ld_a_ix(22)
        if sy > 0:
            a.add_a_ix(5)
            a.jr_c(skip)
        else:
            a.sub_ix(5)
            a.jr_c(skip)
        a.cp_n(208)
        a.jr_nc(skip)
        a.ld_c_a()
        a.call_nn("hr_set")
        a.label(skip)
    a.ret()

    # --- CIRCLE x,y,r (page 7, 0x9C00) -----------------------------------
    # IX frame: +0 x, +1 y, +2 d_lo, +3 d_hi, +4 dx, +5 dy;
    # +16 saved IX, +18 saved DE, +20 r, +22 y, +24 x.
    a.at(CIRCLE_CMD)
    a.in_a_n(0x80)
    a.and_n(0x08)
    a.jp_nz("hcirc_cmd")        # bitmap mode: hi-res pixel CIRCLE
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
        "// link 0x2BA9, initializes video defaults and implements",
        "// SOUND/PLAY/COLOR/PLOT/LINE/CIRCLE/HIRES/PIXEL and",
        "// DSAVE/DLOAD/DIR/ERASE flash-disk storage commands.",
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
