#!/usr/bin/env python3
"""Build BitmapDemo.gtp - Galaksija 2.0 hi-res bitmap mode demo.

From-scratch Z80 machine-code program loaded by the normal .gtp loader.
It switches port 0x80 to colour + hi-res bitmap mode (0x09), fills the
32x16 attribute cells with colour bands, fills bitmap RAM 0xE600-0xFFFF with
a 1-pixel checkerboard, draws "GALAKSIJA 2.0" from the embedded 8x13 font,
and waits at 50 Hz until BRK exits and restores the default text screen.

Stdlib only. Layout matches FlappyBird2.gtp:
  0x2C36  word  address of the BASIC stub
  0x2C38  word  address of the BASIC end marker (00 00)
  0x2C3A  program code + embedded font data + BASIC stub "10 A=USR(11322)"
"""
import os
import struct

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "software", "BitmapDemo.gtp")
FONT = os.path.join(ROOT, "assets", "font8.bin")
ORG = 0x2C3A
TEXT = "GALAKSIJA 2.0"
TEXT_ROW = 7
TEXT_COL = (32 - len(TEXT)) // 2


class Asm:
    def __init__(self, org):
        self.org = org
        self.buf = bytearray()
        self.labels = {}
        self.fixups = []

    def pc(self):
        return self.org + len(self.buf)

    def label(self, name):
        self.labels[name] = self.pc()

    def emit(self, *bs):
        self.buf.extend(bs)

    def db(self, data):
        self.buf.extend(data)

    def word(self, val):
        if isinstance(val, str):
            pos = len(self.buf)
            self.fixups.append((pos, val, False))
        else:
            pos = None
        self.buf.extend(b"\x00\x00" if pos is not None else
                        struct.pack("<H", val))

    def n16(self, op, val):
        for b in op:
            self.buf.append(b)
        self.word(val)

    def rel(self, op, target):
        self.buf.append(op)
        pos = len(self.buf)
        self.fixups.append((pos, target, True))
        self.buf.append(0)

    def resolve(self):
        for pos, target, is_rel in self.fixups:
            addr = self.labels[target] if isinstance(target, str) else target
            if is_rel:
                off = addr - (self.org + pos + 1)
                if not -128 <= off <= 127:
                    raise ValueError("relative jump out of range: %s" % target)
                self.buf[pos] = off & 0xFF
            else:
                struct.pack_into("<H", self.buf, pos, addr & 0xFFFF)
        return bytes(self.buf)


def glyph_index(ch):
    c = ord(ch)
    if c >= 64:
        if c < 96:
            c -= 64
        elif c >= 128:
            c = (c - 128 + 64) if c < 192 else (c - 192 + 64)
    return c & 0x7F


def font_data():
    raw = open(FONT, "rb").read()
    glyphs = [raw[glyph_index(ch) * 13:glyph_index(ch) * 13 + 13] for ch in TEXT]
    out = bytearray()
    for gy in range(13):
        for g in glyphs:
            out.append(g[gy])
    return bytes(out)


def assemble():
    a = Asm(ORG)
    a.label("entry")
    a.n16([0xED, 0x73], "sp_save")          # ld (sp_save),sp
    a.n16([0x31], 0x67F0)                    # ld sp,67F0
    a.emit(0xFB)                             # ei
    a.emit(0x3E, 0x09, 0xD3, 0x80)           # ld a,9 / out (80),a

    # Fill primary attributes 32x16: bg = row&7, fg = 8+group (4 cells each).
    a.emit(0x21, 0x00, 0xE0)                 # ld hl,E000
    a.emit(0x16, 0x00)                       # ld d,0
    a.label("attr_row")
    a.emit(0x7A, 0xE6, 0x07)                 # ld a,d / and 7
    for _ in range(4):
        a.emit(0x87)                         # add a,a (x4 -> bg<<4)
    a.emit(0x4F)                             # ld c,a
    a.emit(0x7A, 0xFE, TEXT_ROW)             # ld a,d / cp TEXT_ROW
    a.rel(0x28, "attr_textrow")              # jr z,attr_textrow
    a.emit(0x06, 0x08, 0x1E, 0x08)           # ld b,8 / ld e,8
    a.label("attr_group")
    a.emit(0x7B, 0xB1, 0x77, 0x23)           # ld a,e / or c / ld (hl),a / inc hl
    a.emit(0x77, 0x23, 0x77, 0x23, 0x77, 0x23)  # 3 more cells
    a.emit(0x1C)                             # inc e
    a.rel(0x10, "attr_group")                # djnz attr_group
    a.rel(0x18, "attr_nextrow")              # jr attr_nextrow
    a.label("attr_textrow")
    a.emit(0x06, 32, 0x3E, 0x0F)             # ld b,32 / ld a,0F
    a.label("attr_textloop")
    a.emit(0x77, 0x23)                       # ld (hl),a / inc hl
    a.rel(0x10, "attr_textloop")
    a.label("attr_nextrow")
    a.emit(0x14, 0x7A, 0xFE, 16)             # inc d / ld a,d / cp 16
    a.rel(0x20, "attr_row")                  # jr nz,attr_row

    # Fill bitmap RAM 0xE600-0xFFFF with 1px checkerboard (0xAA/0x55 rows).
    a.emit(0x21, 0x00, 0xE6, 0x3E, 0xAA, 0x16, 208)
    a.label("bm_row")
    a.emit(0x06, 32)
    a.label("bm_col")
    a.emit(0x77, 0x23)                       # ld (hl),a / inc hl
    a.rel(0x10, "bm_col")
    a.emit(0x2F, 0x15)                       # cpl / dec d
    a.rel(0x20, "bm_row")

    # Copy 13x13 embedded glyph bytes into bitmap row TEXT_ROW, cols TEXT_COL.
    dest = 0xE600 + TEXT_ROW * 13 * 32 + TEXT_COL
    a.n16([0x21], dest)                      # ld hl,dest
    a.n16([0x11], "font_data")               # ld de,font_data
    a.emit(0x0E, 13)                         # ld c,13 (D is DE high byte!)
    a.label("txt_row")
    a.emit(0x06, len(TEXT))                  # ld b,13
    a.label("txt_col")
    a.emit(0x1A, 0x77, 0x13, 0x23)           # ld a,(de) / ld (hl),a / inc de / inc hl
    a.rel(0x10, "txt_col")
    a.emit(0x7D, 0xC6, 32 - len(TEXT))       # ld a,l / add a,19
    a.emit(0x6F)                             # ld l,a
    a.rel(0x30, "txt_nc")                    # jr nc,txt_nc
    a.emit(0x24)                             # inc h
    a.label("txt_nc")
    a.emit(0x0D)                             # dec c
    a.rel(0x20, "txt_row")

    # Wait for 50 Hz frames; BRK key (code 49 at 0x2031) exits.
    a.label("mainloop")
    a.emit(0x76)                             # halt
    a.n16([0x3A], 0x2031)                    # ld a,(2031)
    a.emit(0xE6, 0x01)                       # and 1
    a.n16([0xC2], "mainloop")                # jp nz,mainloop

    # Restore defaults: colour mode, primary attrs, return to BASIC.
    a.emit(0x3E, 0x01, 0xD3, 0x80)           # ld a,1 / out (80),a
    a.emit(0x21, 0x00, 0xE0, 0x11, 0x01, 0xE0, 0x01, 0xFF, 0x01)
    a.emit(0x36, 0x0F, 0xED, 0xB0)           # ld (hl),0F / ldir
    a.emit(0x21, 0x00, 0x28, 0x11, 0x01, 0x28, 0x01, 0xFF, 0x01)
    a.emit(0x36, 0x20, 0xED, 0xB0)           # clear text screen to spaces
    a.emit(0x21, 0x00, 0x28, 0x22, 0x68, 0x2A)  # cursor ptr 0x2A68 = 0x2800
    a.n16([0xED, 0x7B], "sp_save")           # ld sp,(sp_save)
    a.emit(0xC9)                             # ret

    a.label("sp_save")
    a.db(b"\x00\x00")
    a.label("font_data")
    a.db(font_data())
    return a.resolve(), a.labels


def block(typ, payload):
    return bytes([typ]) + struct.pack("<I", len(payload)) + payload


def datablock(start, body):
    payload = bytearray([0xA5]) + struct.pack("<HH", start, start + len(body))
    payload += body
    crc = (0xFF - (sum(payload) & 0xFF)) & 0xFF
    payload += bytes([crc, 0x00])
    return block(0, payload)


def main():
    code, labels = assemble()
    stub_addr = ORG + len(code)
    stub = (struct.pack("<H", 10) + ("A=USR(%d)" % ORG).encode("ascii") +
            b"\x0D\x00\x00")
    end_addr = stub_addr + len(stub) - 2
    body = struct.pack("<HH", stub_addr, end_addr) + code + stub
    out = block(0x10, b"BITMAP DEMO\x00") + datablock(0x2C36, body)
    with open(OUT, "wb") as f:
        f.write(out)
    print("wrote %s (%d bytes): code+font %d bytes at 0x%04X..0x%04X, "
          "stub 0x%04X..0x%04X" %
          (OUT, len(out), len(code), ORG, ORG + len(code) - 1,
           stub_addr, end_addr + 2))


if __name__ == "__main__":
    main()
