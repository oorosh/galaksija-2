#!/usr/bin/env python3
"""Build the Galaksija 2.0 extension ROM C (R11/R8).

ROM C is an 8 KB EPROM mapped at 0x8000-0x9FFF. While port 0x82 bit 0 = 1
(reset state) its first 4 KB also overlay ROM A at 0x0000-0x0FFF, so the Z80
reset vector enters ROM C's cold-start code.  That code reveals the untouched
ROM A, performs the normal Galaksija boot, initialises ROM B, redirects the
BASIC command link at RAM 0x2BA9 to ROM C and enters BASIC.  See docs/SPEC.md
section 6.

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
    for kw, page in ((b"SOUND", 1), (b"PLAY", 2)):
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
    a.rst8()                    # channel -> HL
    a.ld_a_l()
    a.cp_n(3)
    a.jp_nc("err0")
    a.push_hl()                 # [ch]
    a.call_nn(0x0005)           # ',' + note -> HL
    a.ld_a_h()
    a.or_a()
    a.jr_nz("err1")
    a.ld_a_l()
    a.cp_n(31)
    a.jr_c("err1")
    a.cp_n(96)
    a.jr_nc("err1")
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
    a.jr_nz("err2")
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
    a.rst30()

    a.label("err0")
    a.jp_nn(0x078F)             # WHAT?
    a.label("err1")
    a.pop_bc()                  # discard saved channel
    a.jp_nn(0x078F)
    a.label("err2")
    a.pop_de()                  # discard saved period
    a.pop_bc()                  # discard saved channel
    a.jp_nn(0x078F)

    # Note period table: MIDI notes 31..95, 12-bit AY tone periods.
    a.at(NOTE_TABLE)
    for midi in range(31, 96):
        tp = note_period(midi)
        a.emit(tp & 0xFF, (tp >> 8) & 0xFF)

    # Mixer values: noise off all, only selected tone A/B/C enabled.
    a.at(MIX_TABLE)
    a.emit(0x3E, 0x3D, 0x3B)

    a.resolve()
    rom = bytes(a.buf)
    assert len(rom) <= SIZE, len(rom)
    return rom.ljust(SIZE, b"\x00")


def header(rom):
    lines = [
        "// Galaksija 2.0 extension ROM C (8 KB at 0x8000-0x9FFF).",
        "// Generated by tools/make_romc.py - do not edit by hand.",
        "// Cold-boots through the port 0x82 overlay at 0x0000, hooks BASIC",
        "// link 0x2BA9 and implements SOUND/PLAY. See docs/SPEC.md section 6.",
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
