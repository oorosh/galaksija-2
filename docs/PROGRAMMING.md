# Programming Galaksija 2.0

This guide covers writing software for the Galaksija 2.0 reference emulator.
It describes what works **now**; all documented v1 requirements are
implemented. Read `docs/SPEC.md` and `docs/REQUIREMENTS.md` before adding a
new hardware-visible feature.

---

## 1. What currently runs

- **Galaksija 1 ROM A + ROM B + character ROM**: original BASIC, monitor,
  assembler/disassembler, cassette routines.
- **Original memory map and timing** (Z80A @ 3.072 MHz, 50 Hz IRQ).
- **Colour mode** (2.0 extension, enabled by default).
- **Hi-res bitmap mode** (2.0 extension, port `0x80` bit 3): 256×208 1-bpp
  bitmap at `0xE600–0xFFFF`, coloured per 8×13 cell by primary attributes.
- **Sound**: YM2149 PSG at 3.072 MHz (3 tone channels, noise, envelope);
  host playback via USB WebAudio; ROM B `OUT` commands and BASIC 2.0
  `SOUND`/`PLAY` commands (ROM C).
- **ROM C / BASIC 2.0 extension**: 8 KB EPROM at `0x8000–0x9FFF`, boot
  overlay on port `0x82`, command link hooked at `0x2BA9`; provides `SOUND`,
  `PLAY`, `COLOR`, `PLOT`, `LINE`, `CIRCLE` (64×48 block graphics and hi-res
  pixel mode), `HIRES` and `PIXEL`.
- **Flash-disk storage**: ports `0x84–0x88` and BASIC 2.0 `DSAVE`/`DLOAD`/
  `DIR`/`ERASE` (64 KB reference disk; persists across power cycles on the
  RP2040 board).
- 50 Hz frame timing (61440 T-states per frame).

All documented v1 requirements (R1–R13) are implemented; see §7 for the API
summary.

---

## 2. Machine map

| Range | Use |
|---|---|
| `0x0000–0x0FFF` | ROM A (original OS / video routine / BASIC) |
| `0x1000–0x1FFF` | ROM B (original extra BASIC, assembler, monitor) |
| `0x2000–0x27FF` | peripherals; keyboard keys at `0x2000 + key_code` |
| `0x2800–0x29FF` | video RAM: 512 chars, row-major 32×16 |
| `0x2A00–0x3FFF` | Galaksija 1 base RAM (system variables, BASIC program) |
| `0x4000–0x67FF` | Galaksija 2.0 extra RAM: 16 KB total SRAM at `0x2800–0x67FF` |
| `0x8000–0x9FFF` | ROM C, 8 KB Galaksija 2.0 extension EPROM (BASIC 2.0 commands) |
| `0xE000–0xE5FF` | colour attribute RAM, 3 planes (see §4) |
| `0xE600–0xFFFF` | hi-res bitmap RAM, 6,656 bytes (32 bytes/row × 208 rows, see §4) |

**Port `0x82` (boot overlay latch, reset bit 0 = 1):** while bit 0 is set,
reads at `0x0000–0x0FFF` come from ROM C's first 4 KB instead of ROM A.
ROM C's cold-start code clears it at boot, writes port `0x80 = 1` and
clears the attribute/bitmap RAM to the documented reset defaults, revealing
the untouched ROM A and ROM B and installing the `SOUND`/`PLAY` command link.
Applications must not
set port `0x82` unless they intentionally remap the low 4 KB; writing 0
restores ROM A. (Reading port `0x82` returns bit 0.)

BASIC warm-start entry: `PC = 0x0317` (emulator uses this after loading a
`.gtp`; the loader clears the screen and resets ROM A's screen cursor pointer
at `0x2A68` to `0x2800` so the prompt appears once at the top).

### Keyboard
A key is pressed when reading its address returns bit 0 = 0 (`0xFE`), released
`0xFF`. Codes (write/read `0x2000 + code`):

| Code | Key | Code | Key | Code | Key |
|---|---|---|---|---|---|
| 1–26 | A–Z | 27 | Up | 28 | Down |
| 29 | Left | 30 | Right | 31 | Space |
| 32–41 | 0–9 | 42 | `;` | 43 | `:` |
| 44 | `,` | 45 | `=` | 46 | `.` |
| 47 | `/` | 48 | RET | 49 | BRK |
| 50 | REPT | 51 | DEL | 52 | LIST |
| 53 | SHIFT | | | | |

Shift+letter in the original ROM gives Serbian Latin:
`SHIFT+X` = Č (0x5B), `SHIFT+C` = Ć (0x5C), `SHIFT+Z` = Ž (0x5D),
`SHIFT+S` = Š (0x5E); there is no Đ in the original charset.
Shifted digits/symbol keys are handled by ROM A.

---

## 3. Screen and character set

- 32 columns × 16 rows, 8×13 character cells = 256×208 pixels, displayed in
  4:3 like the original PAL TV.
- Each screen byte at `0x2800 + row*32 + col`:
  - `0x20–0x7E` normal ASCII-like characters (uppercase only originally)
  - `0x5B–0x5E` = Č, Ć, Ž, Š
  - `0x80–0xBF` = 2×3 block graphics in one character cell:
    `code = 0x80 | mask`, bits `0`=top-left, `1`=top-right, `2`=middle-left,
    `3`=middle-right, `4`=bottom-left, `5`=bottom-right.
    Example: `0x80 | 0x01 = 0x81` top-left block; `0xBF` full block;
    `0x80` empty.
- Character glyphs come from the embedded 8×13 font (originally 128 glyphs);
  block pixels are 4 px wide (2 per cell) and 4/5/4 px tall for the 3 rows.

---

## 4. Colour mode

- **Control port `0x80`** (reset value `1`):
  - bit 0 = 1 enables 2.0 colour attributes; 0 = legacy monochrome view.
  - bit 1 = **3-band foreground mode** (tricolour cells), reset 0.
    Use `3` to enable colour + tricolour.
  - bit 2 = **right-half foreground override**, reset 0. When set, glyph
    pixel columns 4–7 use the tertiary attribute plane; columns 0–3 keep the
    band colour. Use `7` for colour + 3-band + right-half split.
  - bit 3 = **hi-res bitmap mode**, reset 0. Use `9` for colour bitmap (or
    `1` for mono bitmap). Reading port `0x80` returns bits 0–3.
- **Primary attributes**: 512 bytes, one per 8×13 character cell, row-major
  32×16: `attr = (background << 4) | fg_top`, nibbles are palette 0–15.
  Reset to `0x0F` (paper white on void).
- **Secondary attributes**: 512 bytes at `0xE200–0xE3FF`, one per cell:
  `attr2 = (fg_bottom << 4) | fg_middle`; reset to `0xFF`.
  With port bit 1 = 0 every pixel row uses `fg_top` (plain 2-colour cell).
  With bit 1 = 1, glyph pixel rows 0–3 use `fg_top`, rows 4–8 use `fg_middle`
  and rows 9–12 use `fg_bottom`. Background is shared. These bands line up
  with the 3 block-graphics rows, so one cell can show three colours
  (e.g. yellow head, red body, blue pants).
- **Tertiary attributes**: 512 bytes at `0xE400–0xE5FF`, one per cell: low
  nibble = foreground colour for glyph pixel columns 4–7 (right 4 px block
  column); high nibble reserved (0). Reset low nibble to `15` (`0x0F`). Used
  only when port `0x80` bit 2 = 1; ignored otherwise. Combined with bit 1 it
  splits a cell both into 3 vertical bands and left/right halves — e.g. a
  lying-down 3-block sprite with yellow head, red body and blue pants across
  two cells.
- Attributes are always present; original Galaksija 1 software simply never
  touches them, so it displays in the default paper-white-on-void colour look.
- The reset defaults above are written by ROM C cold boot (port `0x80 = 1`,
  attributes `0x0F`/`0xFF`/`0x0F`, bitmap `0x00`), so real SRAM power-up
  contents do not matter.

### Hi-res bitmap mode (port `0x80` bit 3)

- Set port `0x80` bit 3 to display a **256×208 1-bpp bitmap** instead of the
  character/block screen. Bit 0 still selects colour vs mono; bits 1–2
  (3-band/right-half) are ignored in bitmap mode. Reset = off (`0`).
- **Bitmap RAM** is ordinary R/W memory at **`0xE600–0xFFFF`** (6,656 bytes):
  32 bytes per row × 208 rows, top-to-bottom. Pixel `(x, y)` (`x` 0–255,
  `y` 0–207) is at `0xE600 + y*32 + (x >> 3)`, bit `7 - (x & 7)`;
  `1` = foreground, `0` = background. Reset fills it with `0x00`.
- **Colour** comes from the primary attribute plane per 8×13 cell
  (`cell col = x >> 3`, `cell row = y / 13`): `fg = attr & 15`,
  `bg = (attr >> 4) & 15` from the Jadran 16 palette. With bit 0 = 0 the
  legacy monochrome colours are used. Secondary/tertiary planes are ignored
  in bitmap mode. Character screen RAM `0x2800–0x29FF` remains readable and
  writable but is not displayed until bit 3 is cleared.

```asm
; colour hi-res bitmap; paint left 4 pixels of row 0 foreground
        ld      a,9
        out     (0x80),a       ; colour + hi-res bitmap mode
        ld      hl,0xE600
        ld      (hl),0xF0      ; row 0, pixels x=0..3 on, x=4..7 off
```

### Jadran 16 palette (fixed hardware palette)

| # | Name | RGB | # | Name | RGB |
|---|---|---|---|---|---|
| 0 | void | `#0A0D12` | 8 | slate | `#4A5362` |
| 1 | blue | `#1F4E9E` | 9 | sky | `#5B8CFF` |
| 2 | red | `#A83232` | 10 | coral | `#FF6B63` |
| 3 | magenta | `#7D3C98` | 11 | orchid | `#D58AFF` |
| 4 | green | `#2F7D4F` | 12 | mint | `#5FD98A` |
| 5 | cyan | `#1B7F8C` | 13 | cyan | `#4FD8E5` |
| 6 | ochre | `#B8861B` | 14 | sunflower | `#FFD166` |
| 7 | parchment | `#B8B0A0` | 15 | paper | `#FFF4DC` |

Normal colours 0–7 work well as backgrounds with paper foreground; bright
colours 8–15 work well as foreground on void (all ≥ 6:1 contrast).

### Attribute access (normative)

Attributes are ordinary memory at **`0xE000–0xE1FF`** (primary),
**`0xE200–0xE3FF`** (secondary bands) and **`0xE400–0xE5FF`** (tertiary
right-half override):

```asm
; Enable colour mode and set cell (col 0,row 0) to bright paper on blue
        ld      a,1
        out     (0x80),a       ; enable colour mode (bit 1 = 0)
        ld      hl,0xE000
        ld      (hl),0x1F      ; bg = 1 (blue), top fg = 15 (paper)

; Tricolour cell: yellow top, red middle, blue bottom on void
        ld      a,3
        out     (0x80),a       ; enable colour + 3-band foreground mode
        ld      hl,0xE000
        ld      (hl),0x0E      ; bg = 0 (void), top fg = 14 (sunflower)
        ld      hl,0xE200
        ld      (hl),0x9A      ; bottom fg = 9 (sky), middle fg = 10 (coral)

; Right-half override: set cell right 4 px column to yellow
        ld      a,7
        out     (0x80),a       ; colour + 3-band + right-half override
        ld      hl,0xE400
        ld      (hl),0x0E      ; right-half foreground = 14 (sunflower)
```

**Address is final:** `0xE000–0xE5FF` is the normative Galaksija 2.0 attribute
aperture (`docs/SPEC.md`). The 2.0 machine has 16 KB SRAM ending at `0x67FF`,
so the range is free; a real 2.0 video board decodes it and excludes it from
RAM chip-select. The original 54 KB Galaksija 1 expansion is not part of the
2.0 configuration, and the proposed port aperture was rejected as unnecessary.
Write the plane addresses directly (or through a constant/helper).

---

## 5. Sound — YM2149

Hardware contract: Yamaha **YM2149** (AY-3-8910 register-compatible PSG),
clocked at **3.072 MHz** (CPU clock).

- **Port `0x00` (alias `0xBE`)**: register select (write)
- **Port `0x01` (alias `0xBF`)**: register data write (reads return `0xFF`)
- Registers reset to `0` (silent); sound is mono, mixed from 3 channels.

| Reg | Use |
|---|---|
| R0/R1 | channel A tone period (12-bit fine/coarse) |
| R2/R3 | channel B tone period |
| R4/R5 | channel C tone period |
| R6 | noise period (5-bit) |
| R7 | mixer: bits 0–2 = tone disable A/B/C, bits 3–5 = noise disable A/B/C |
| R8–R10 | volume A/B/C: bits 0–3 = level 0–15, bit 4 = use envelope |
| R11/R12 | envelope period (16-bit fine/coarse) |
| R13 | envelope shape (CONT 8, ATT 4, ALT 2, HOLD 1) |
| R14/R15 | I/O ports (stored, not wired) |

Frequencies: tone `f = clock / (16 × TP)` (TP=0 treated as 1);
noise shift `f = clock / (16 × NP)`; envelope 32 half-steps of
`8 × EP` clocks each. Example: TP=436 → ~440 Hz at 3.072 MHz.

### BASIC 2.0 `SOUND` and `PLAY` (ROM C)

ROM C is already linked at boot; no `USR(4096)` needed for these commands:

```basic
SOUND 0,180      : REM select AY R0, write 180
SOUND 1,1        : REM select AY R1, write 1 (TP = 436 ~ 440 Hz)
SOUND 8,15       : REM channel A volume 15
SOUND 7,254      : REM mixer: tone A only, noise off
PLAY 1,60,25     : REM channel B, MIDI 60 (C4), 25 ticks = 0.5 s, then mute
```

- `SOUND reg,data` writes `data` to AY register `reg & 15` (same register
  select/data ports 0xBE/0xBF under the hood).
- `PLAY channel,note,duration`: `channel` 0=A, 1=B, 2=C; `note` MIDI 31–95
  (G1–B6, equal-tempered, A4=440 Hz); `duration` in 50 Hz ticks (20 ms each,
  0–32767). It programs that channel's tone period, volume 15 and mixer (only
  the chosen tone, no noise), waits with interrupts enabled, then mutes all
  three volumes (`R8–R10 = 0`). `PLAY` blocks BASIC while the note sounds
  (use short durations for sound effects). Invalid arguments print `WHAT?`.
- Preset period table: 65 entries at `0x8C00`; mixer masks at `0x8D00`;
  command handlers at `0x8400` (`SOUND`) and `0x8800` (`PLAY`).

### Test tone from BASIC using ROM B `OUT`

ROM B provides `OUT port,value`. Initialise ROM B first with `A=USR(4096)`
(one-time per reset), then at `READY`:

```basic
A=USR(4096)
OUT 0,7
OUT 1,254
OUT 0,8
OUT 1,15
OUT 0,0
OUT 1,180
OUT 0,1
OUT 1,1
```

R7=254 (0xFE) enables tone A only; R8=15 sets volume max; R0=180 + R1=1 gives
TP=436 (~440 Hz). Mute with:

```basic
OUT 0,8
OUT 1,0
```

Make sure the browser tab has been clicked or a key pressed at least once so
WebAudio is allowed to start. The emulator sends 22050 Hz 16-bit mono PCM over
USB `RSP_AUDIO (0x84)` to the TV page; a real machine uses the YM2149 analog
output through an amp/speaker.

---

## 6. Writing and running a test program

### In BASIC
Boot (or click **Reset** in the web TV), type at `READY`:
```basic
10 PRINT "HELLO GALAKSIJA 2.0"
20 GOTO 10
RUN
```
Original BASIC commands (`PRINT`, `INPUT`, `IF/ELSE`, `FOR/NEXT`, `GOTO`,
`CALL/RETURN`, `DOT`, `UNDOT`, `HOME`, `LIST`, `SAVE`, `OLD`, ...) are the
Galaksija 1 set. Lowercase is not in the original character ROM.

### Color attribute quick test (Z80 machine code)

ROM C already provides BASIC `COLOR bg,fg` (fills all attribute planes and
enables colour mode) plus block-graphics `PLOT`/`LINE`/`CIRCLE`. A Z80 test
program can also write attributes directly (normative `0xE000–0xE5FF`
aperture):

```asm
; paint cell (0,0) background=2(red) fg=15(paper), everything else default
        ld      a,1
        out     (0x80),a
        ld      hl,0xE000
        ld      (hl),0x2F
        ret
```

### BASIC 2.0 colour and block graphics (ROM C)

The screen is 32×16 character cells; each cell also holds a **2×3 block
grid**, giving a **64×48 block canvas** (`x` 0–63 left-right, `y` 0–47
top-bottom). Block characters are `0x80 | mask` (bits 0=top-left,
1=top-right, 2=middle-left, 3=middle-right, 4=bottom-left, 5=bottom-right).

```basic
COLOR 2,14                 : REM red background, yellow foreground, all cells
PLOT 10,10,1               : REM set one block at x=10,y=10
PLOT 10,10,0               : REM clear that block
LINE 0,45,63,45            : REM horizontal line near the bottom
CIRCLE 32,24,10            : REM circle outline in the middle
```

- `COLOR bg,fg`: `bg`, `fg` 0–15 (Jadran 16 palette, §4). Sets all 512 cells
  to `(bg<<4)|fg`; secondary/tertiary planes are set to `fg` so 3-band and
  right-half modes stay uniform; writes port `0x80 = 1` (colour on, 3-band
  and right-half off). Invalid values print `WHAT?`.
- `PLOT x,y,c`: `x` 0–63, `y` 0–47, `c` = 1 set / 0 clear. If the target
  character cell is not block graphics (`0x80–0xBF`), it is replaced by a
  blank block cell (`0x80`) first.
- `LINE x1,y1,x2,y2`: outlines a 1-block-wide Bresenham line, setting blocks.
- `CIRCLE x,y,r`: midpoint circle outline, `r` 0–47, clipped to the screen,
  setting blocks. Note the classic integer circle includes both `(0,r)` and
  `(1,r)`-style points when `r` is small, so some cells hold two bits.
- Commands run as BASIC statements on one line; use short commands or `:`
  separators. Invalid arguments print `WHAT?` and return to `READY`.
  Handler entries: `COLOR 0x9000`, `PLOT 0x9400`, `LINE 0x9800`,
  `CIRCLE 0x9C00`.

### BASIC 2.0 hi-res bitmap commands (ROM C)

```basic
HIRES 1                  : REM switch to colour hi-res bitmap (port 0x80 = 9)
COLOR 0,15               : REM black background / paper fg (keeps bitmap mode)
PIXEL 10,10,1            : REM set pixel at x=10,y=10 (x 0..255, y 0..207)
PIXEL 10,10,0            : REM clear that pixel
PLOT 20,20,1             : REM in bitmap mode PLOT = PIXEL
LINE 0,0,255,207         : REM hi-res Bresenham line, sets pixels on
CIRCLE 128,104,40        : REM hi-res midpoint circle outline (r 0..207)
HIRES 0                  : REM return to text/block mode
```

- `HIRES n`: `0` = colour text/block mode (port `0x80 = 1`), `1` = colour
  hi-res bitmap mode (port `0x80 = 9`). Invalid values print `WHAT?`.
- `PIXEL x,y,c`: writes a pixel in bitmap RAM (`0xE600–0xFFFF`) using the
  primary attribute cell `(bg, fg)` colours; `c` = 1 set, 0 clear. Works in
  either display mode without changing port `0x80`. Invalid `x`/`y`/`c`
  print `WHAT?`.
- While bitmap mode is active (port `0x80` bit 3 = 1), `PLOT x,y,c` behaves
  like `PIXEL`; `LINE x1,y1,x2,y2` and `CIRCLE x,y,r` switch to hi-res pixel
  coordinates `x` 0–255, `y` 0–207, `r` 0–207 and set pixels on (circles are
  clipped at screen edges). With bit 3 = 0 all three keep their existing
  64×48 block-graphics behaviour.
- `COLOR bg,fg` preserves bitmap bit 3, so it recolours hi-res cells without
  leaving bitmap mode.
- Entry stubs: `HIRES 0x8430`, `PIXEL 0x8434`.

### Flash-disk storage (R9/R11, ROM C)

Galaksija 2.0 adds a byte-writable flash/EEPROM-equivalent disk on I/O ports
**`0x84–0x88`** (64 KB / 256 × 256-byte sectors in the reference emulator;
protocol addresses up to 512 KB / 2,048 sectors). Original cassette `SAVE` and
`OLD` stay completely untouched.

| Port | Name | Access | Description |
| --- | --- | --- | --- |
| `0x84` | `DISK_DATA` | R/W | Byte at `(sector, offset)`, auto-increments `offset` (`255→0` advances `sector`) |
| `0x85` | `DISK_OFFSET` | R/W | Byte offset `0–255` within the current sector |
| `0x86` | `DISK_SEC_L` | R/W | Sector number bits `0–7` |
| `0x87` | `DISK_SEC_H` | R/W | Sector number bits `8–10` |
| `0x88` | `DISK_CTRL` | W/R | Read: bit 0 ready, bit 1 writable, bit 2 busy, bit 3 error, bits 4–7 capacity (`0`=64 KB, `1`=128 KB, `2`=256 KB, `3`=512 KB). Write: `0x00` reset pointer & clear error, `0x01` erase sector (`0xFF`), `0x02` commit/sync |

Sectors 0–1 hold a 32-entry flat directory (16 bytes/entry: 8-byte uppercase
space-padded name, flags `0x01`, reserved, load address LE `0x2C36`, length LE,
start sector LE). Disk contents survive CPU resets and power cycles (on the
RP2040 board, `0x02` commit writes dirty 4 KB blocks to the last 64 KB of
flash and the image is loaded at boot; host builds keep it in RAM).

```basic
10 PRINT "HELLO"
DSAVE "HELLO"              : REM save BASIC program 0x2C36..(0x2C38)
NEW
DIR                        : REM list saved files and byte sizes
DLOAD "HELLO"              : REM load back into 0x2C36..
RUN
ERASE "HELLO"              : REM remove directory entry
```

- Filenames are 1–8 characters inside quotes (folded to uppercase).
- Missing/invalid filenames, empty/overlong names, full disk or oversized
  programs print `WHAT?`.
- Entry stubs in ROM C: `DSAVE 0x8420`, `DLOAD 0x8424`, `DIR 0x8428`,
  `ERASE 0x842C`.

### Loading `.gtp`
- In the browser TV: **Load .GTP**, choose a file from
  `GALAKSIJA2/SOFTWARE/` (57 classic programs + `AYTEST.GTP` sound test +
  `BitmapDemo.gtp` hi-res bitmap demo + `JumpingJack2.gtp` / `TetrisPlus2.gtp`
  colour+sound remakes + `FlappyBird2.gtp` + `JetpackJoyride.gtp` included) or
  `GALAKSIJA2/SOFTWARE 2.0/` (the 2.0-only `AYTEST.GTP`, `BitmapDemo.gtp`,
  `JumpingJack2.gtp`, `TetrisPlus2.gtp`, `FlappyBird2.gtp` and
  `JetpackJoyride.gtp`), or your own `.gtp`.
- `BitmapDemo.gtp` (built by `tools/make_bitmap_demo.py`, stdlib only) enables
  colour hi-res bitmap mode (port `0x80` = 9), fills the attribute cells with
  colour bands, fills bitmap RAM with a 1-pixel checkerboard and draws
  "GALAKSIJA 2.0" from the 8×13 font; BRK clears the screen, resets the cursor
  and restores text mode/attrs at the top `READY` prompt.
- `JumpingJack2.gtp` is the original Jumping Jack rebuilt for Galaksija 2.0:
  row-coloured playfield, a tricolour player sprite and 3-channel YM2149
  music + SFX. `AYTEST.GTP` is a short YM2149 test tone.
- `FlappyBird2.gtp` is an original Galaksija 2.0 game built from scratch
  (source/build: `tools/make_flappy.py`): 64x48 block-graphics playfield with
  blue sky, mint pipes, ochre ground and a yellow/coral bird (3-band colour
  attributes keep bird and pipe colours separate in shared cells); SPACE or Up
  flaps, SPACE retries, BRK exits to the top `READY` prompt and restores
  attributes/AY; YM2149 channel A
  SFX for flap, score and crash; title screen, score HUD and GAME OVER screen.
- `JetpackJoyride.gtp` is an original Galaksija 2.0 game built from scratch
  (source/build: `tools/make_jetpack.py`): 64x48 block-graphics lab playfield
  with ceiling girder, wall seams and yellow/black hazard floor, cyan/white
  ceiling- and floor-mounted electric zappers, gold coins and a large
  multi-colour jetpack Barry sprite with flickering thrust flame; hold SPACE
  or Up to thrust (release to fall), dodge zappers, collect coins, score HUD
  with coin icon, title / GAME OVER / SPACE retry screens, YM2149 channel A
  engine rumble and coin/score/crash SFX; BRK exits to the top `READY` prompt
  and restores attributes/AY.
- `TetrisPlus2.gtp` is the original 1988 Tetris Plus (by Dragoljub Obradivić)
  rebuilt for Galaksija 2.0: coloured playfield/UI (port `0x80` 3-band mode +
  attribute planes) with one fixed solid colour per tetromino (I cyan,
  O yellow, T purple, S green, Z red, J blue, L orange) that stays constant
  while the piece falls/moves/rotates, is kept on locked blocks, and is shown
  in the NEXT preview; 3-channel YM2149 **Korobeiniki (Tetris theme)** music
  with bass/harmony accompaniment that keeps time even while SFX play; SFX
  for move, rotate, hard drop, lock, line clear, level up and game over.
  BRK exits and restores original attributes/port 0x80/AY state.
- The browser parses GTP blocks (legacy single-block and modern multi-block),
  writes RAM through the USB protocol, clears the screen/cursor and
  warm-starts BASIC (`0x0317`), then you type `RUN` + `Enter`.
- `.GTP` tooling from the community: `bin2gtp` / `gtp2wav` from `jl-uboot-tool`
  and `mejs/galaksija`; see also `z88dk`'s Galaksija target.

### Testing Galaksija 1 compatibility
Before calling a program/firmware change done, verify:
1. Boots straight to original `@'READY` (no boot animation).
2. `PRINT 1+1` → `2`; program entry/LIST/RUN works.
3. Load and run at least one real `.gtp` from `SOFTWARE/`.
4. Legacy colour-off path works if you touched video/attributes
   (`OUT (0x80),A` with bit 0 = 0 gives mono rendering).

---

## 7. Implementation status

All documented v1 requirements (R1–R13) are implemented:
- `SOUND`/`PLAY` (ROM C `0x8400`/`0x8800`), `COLOR`/`PLOT`/`LINE`/`CIRCLE`
  (ROM C `0x9000`–`0x9C00`) and `HIRES`/`PIXEL` (ROM C `0x8430`/`0x8434`) —
  see §5 and §6.
- Flash-disk ports `0x84–0x88` and `DSAVE`/`DLOAD`/`DIR`/`ERASE` — see §6.
- Hi-res bitmap mode via port `0x80` bit 3 and bitmap RAM
  `0xE600–0xFFFF` — see §4.
- The video aperture is final at `0xE000–0xFFFF` (colour attributes +
  bitmap RAM).

Future extensions follow `docs/SPEC.md` and `AGENTS.md`: specify the
hardware-visible interface first, implement it in the emulator core, and add a
Z80 conformance test.

---

## 8. Credits and sources

**Special thanks to Voja Antonić — the legend behind Galaksija.**

- **Original Galaksija** (1983), ROM A/B and BASIC: designed by **Voja
  Antonić**. Galaksija Plus ROM-C and monitor sources come from the community
  archives.
- **ROM A / ROM B binaries** (in `assets/`) were extracted from
  [MiSTer-devel/Galaksija_MiSTer](https://github.com/MiSTer-devel/Galaksija_MiSTer)
  (`roms/ROM1.hex`, `roms/ROM2.hex`), an MIT FPGA core by **Hrvoje Čavrak**,
  originally ported from the MiST core by **Gehstock**.
- **Character glyph data** (`web/font8.bin`, `assets/font8.bin`) comes from
  the `FONT8_1bit` table in
  [rpsubc8/ESP32TinyGalaksija](https://github.com/rpsubc8/ESP32TinyGalaksija)
  (based on the x86 emulator by **Miodrag Jevremović, Tomaž Šolc and Peter
  Bakota**), derived from the original Galaksija character ROM.
- **Classic games:** the 57 classic `.gtp` programs in `assets/software/`
  come from the **RetroSpec — ex-YU Računalniška Scena** Galaksija archive
  maintained by **Tomaž Šolc ("Tomcat")**:
  [Galaksija_list.php](https://retrospec.elite.org/users/tomcat/yu/Galaksija_list.php).
  Original authors/notices are credited in each program's title or help
  screen (for example `TetrisPlus.gtp` is “PROGRAM BY DRAGOLJUB OBRADOVIĆ”,
  21.7.1988). `TetrisPlus2.gtp` and `JumpingJack2.gtp` are modified versions
  of those original programs with Galaksija 2.0 colour/sound additions;
  `AYTEST.GTP`, `BitmapDemo.gtp`, `FlappyBird2.gtp` and `JetpackJoyride.gtp`
  were written for this project (`tools/make_bitmap_demo.py` builds
  BitmapDemo.gtp with stdlib only; `tools/make_flappy.py` and
  `tools/make_jetpack.py` build FlappyBird2.gtp / JetpackJoyride.gtp with
  SkoolKit).
- **Third-party projects/libraries:**
  - [superzazu/z80](https://github.com/superzazu/z80) — MIT Z80 emulator core
  - [Raspberry Pi Pico SDK](https://github.com/raspberrypi/pico-sdk) and
    [TinyUSB](https://github.com/hathach/tinyusb) — RP2040 firmware build
  - [DigitalVS/Galaksija-Resources](https://github.com/DigitalVS/Galaksija-Resources)
    — MIT, Vitomir Spasojević (DigitalVS): ROM sources, character generator,
    `Bin2Gtp` by **Tomaž Šolc**, monitor by **Voja Antonić**, and G2024 YM2149
    sound-expansion reference
  - [nikp123/Galaksija-Emulator](https://github.com/nikp123/Galaksija-Emulator)
    — emulator reference (based on
    [emulator.galaksija.org](https://emulator.galaksija.org/))
  - [SkoolKit](https://skoolkit.ca) by **Richard Dymond** — build-time Z80
    assembler/disassembler used to prepare the 2.0 game patches
  - **Galaksija community:** [galaksija.org](http://galaksija.org/) forum and
    [galaksija.net](http://galaksija.net/) / RetroSpec archives.
