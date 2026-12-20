# Galaksija 2.0 — RP2040 USB emulator

Project requirements: [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md) ·
Hardware contract: [`docs/SPEC.md`](docs/SPEC.md) ·
Programming guide (English): [`docs/PROGRAMMING.md`](docs/PROGRAMMING.md) ·
Serbian manual [`docs/PROGRAMMING.sr.md`](docs/PROGRAMMING.sr.md) (HTML version:
`web/PROGRAMMING.HTML` / `PROGRAMMING.HTML` on the `GALAKSIJA2` drive)

First working milestone of the "parallel universe Galaksija 2.0" project:
the RP2040-Zero runs a Galaksija 1-compatible emulator and exposes it to a
PC over native USB CDC. A browser Web Serial app acts as the screen, keyboard
and sound card.

## What works now

- **Onboard WS2812 status LED** (GP16, hardware PIO timing):
  - **blue breathing** = waiting for the USB/web app connection
  - **green** = emulator running / ready
  - **yellow blink** = loading a `.GTP` program

- Z80A (MIT `superzazu/z80` core) at 3.072 MHz, 50 Hz frame interrupt
  (61440 T-states/frame).
- **YM2149 sound** (ports `0x00`/`0xBE` register select, `0x01`/`0xBF` data
  write, 3.072 MHz clock): 3 tone channels, noise, envelope; 22050 Hz signed
  16-bit mono PCM streamed over USB `RSP_AUDIO 0x84` and played via WebAudio.
  Test with `SOFTWARE/AYTEST.GTP`, ROM B `OUT`, or BASIC 2.0 `SOUND reg,data`
  and `PLAY channel,note,duration` (see `docs/PROGRAMMING.sr.md`).
- **ROM C / BASIC 2.0 extension:** 8 KB EPROM at `0x8000-0x9FFF` (generated
  by `tools/make_romc.py`). Port `0x82` bit 0 (reset `1`) overlays its first
  4 KB at `0x0000-0x0FFF` for cold boot; ROM C init clears the overlay,
  sets port `0x80` to colour text mode and initializes the attribute/bitmap
  defaults, initialises ROM B and hooks the RAM BASIC command link at
  `0x2BA9`, chaining unknown keywords to ROM B. Provides `SOUND` (raw YM2149
  register write), `PLAY` (channels A/B/C, MIDI notes 31-95, duration in
  50 Hz ticks, auto-mute), `COLOR bg,fg` (fills all attribute planes and
  enables colour), 64×48 block-graphics `PLOT x,y,c`, `LINE x1,y1,x2,y2` and
  `CIRCLE x,y,r`, plus `HIRES`/`PIXEL` and bitmap-mode pixel
  `PLOT`/`LINE`/`CIRCLE`. Original ROM A/B binaries stay untouched.
- **Galaksija 1 backward compatibility:** original ROM A (4 KB at `0x0000`),
  ROM B (4 KB at `0x1000`), original 8x13 character font, 54-key keyboard
  matrix at `0x2000+code`, original screen at `0x2800-0x29FF`. Galaksija 1
  base RAM stays at `0x2800-0x3FFF` (6 KB); the realistic 1986 Galaksija 2.0
  configuration fits **16 KB total SRAM** at `0x2800-0x67FF`. Boots straight
  to the original `READY` prompt (no boot animation or frontend styling);
  BASIC programs run (`PRINT 1+1`, `SAVE`/`LIST`, etc.).
- USB CDC protocol: 512-byte 32x16 screen frames from RP2040 to PC,
  2-byte key press/release events and reset from PC to RP2040.
- Browser client (`web/`) renders the 256x208 monochrome screen with the
  original font and forwards PC keyboard input.

Milestone 1 was mono/text only. Milestone 2 starts the **Galaksija 2.0
colour extension** (opt-in, so original Galaksija 1 ROMs and software keep
running unchanged by default):

- **I/O port `0x80`**: bit 0 = colour mode enable (reset default `1`), bit 1
  = 3-band foreground mode (reset default `0`), bit 2 = right-half foreground
  override (reset default `0`), bit 3 = hi-res bitmap mode (reset default `0`).
  Bit 0 off gives legacy mono; bit 1 on gives tricolour cells
  (top/middle/bottom glyph pixel bands); bit 2 splits each cell left/right
  using the tertiary plane; bit 3 displays the 256×208 bitmap. Old Galaksija 1
  software never touches this port or the attribute RAM, so it runs unchanged.
- **Colour attribute RAM `0xE000-0xE5FF`** (normative aperture): three
  512-byte planes, one entry per
  32x16 character cell. Primary `0xE000-0xE1FF` = `(bg << 4) | fg_top`,
  secondary `0xE200-0xE3FF` = `(fg_bottom << 4) | fg_middle`, tertiary
  `0xE400-0xE5FF` = right-half foreground (low nibble); reset primary `0x0F`,
  secondary `0xFF`, tertiary `0x0F`.
  With bit 1 set, glyph rows 0-3/4-8/9-12 use top/middle/bottom foreground
  colours; with bit 2 set, glyph columns 4-7 use the tertiary foreground
  (one cell can be yellow/red/blue both vertically and left/right).
- **16-colour "Jadran 16" palette** (UX-tuned, classic 0-7 normal for
  backgrounds/dim, 8-15 bright for foreground):
  0 void `#0A0D12`, 1 blue `#1F4E9E`, 2 red `#A83232`, 3 magenta `#7D3C98`,
  4 green `#2F7D4F`, 5 cyan `#1B7F8C`, 6 ochre `#B8861B`, 7 parchment `#B8B0A0`,
  8 slate `#4A5362`, 9 sky `#5B8CFF`, 10 coral `#FF6B63`, 11 orchid `#D58AFF`,
  12 mint `#5FD98A`, 13 cyan `#4FD8E5`, 14 sunflower `#FFD166`,
  15 paper `#FFF4DC`.
  Paper on void = 17.8:1; bright colours 9-15 are 6.1-13.5:1 on void;
  paper on normal colours 1-5 is 4.3-7.3:1 for readable inverse cells.
  Default attribute at reset is `0x0F` (paper white on void).
- **Hi-res bitmap RAM `0xE600-0xFFFF`** (normative video aperture): 6,656
  bytes, 32 bytes per row × 208 rows, MSB = leftmost pixel (`1` foreground,
  `0` background), reset `0x00`; pixels take the primary attribute cell's
  `(bg, fg)` colours in bitmap mode.
- **Video frame `0x82`**: 512 chars + 512 primary + 512 secondary + 512
  tertiary attributes + 1 flags byte (bit 0 = colour, bit 1 = 3-band fg,
  bit 2 = right-half override, bit 3 = bitmap mode). Browser renders both mono
  and colour modes plus the hi-res bitmap (`0x85` frame, 6,656 bytes when
  changed in bitmap mode).
- Galaksija 2.0 BASIC commands (`COLOR`/`PLOT`/`LINE`/`CIRCLE`, plus
  `HIRES`/`PIXEL` and hi-res pixel `PLOT`/`LINE`/`CIRCLE` when bitmap mode is
  active) and Z80 programs write the extension's mode/attributes/bitmap
  directly through port `0x80` and `0xE000-0xFFFF`.

YM2149 sound, colour, hi-res bitmap, ROM C `SOUND`/`PLAY`/`COLOR`/`PLOT`/
`LINE`/`CIRCLE`/`HIRES`/`PIXEL` and flash-disk storage (`DSAVE`/`DLOAD`/
`DIR`/`ERASE`, persisted across power cycles in the RP2040's flash) are
implemented (see above). All documented v1 requirements (R1–R13) are complete.

## Flash the RP2040-Zero

1. Hold **BOOT** on the RP2040-Zero, plug in USB (or tap RESET while holding
   BOOT) so the `RPI-RP2` drive appears.
2. Copy `galaksija2.uf2` to `RPI-RP2`.
3. The board reboots as **Galaksija 2.0** (USB CDC, `2e8a:000a`).
   It does not expose a serial console; use the web client.

The old LED/switch firmware and FM-1 Transporter are unaffected in flash
until reflashed; the switch on GP0/GP1 is ignored by this firmware.

## Use it from the PC (self-contained on the RP2040)

The RP2040 enumerates as **two USB devices at once**:
- a **CDC serial port** (`Galaksija 2.0`, COMx / `/dev/ttyACM0`) for the
  video/keyboard protocol
- a **read-only USB Mass Storage drive** labelled **`GALAKSIJA2`** (320 KiB
  FAT12), exposing the web app itself (`INDEX.HTM`, `APP.JS`, `FONTDATA.JS`,
  `README.TXT`) plus **`SOFTWARE/`** with 57 classic Galaksija `.gtp` programs
  (Arcade / MiscGames / Misc / Plus collections, with long filenames) plus
  `AYTEST.GTP` (YM2149 test tone), `BitmapDemo.gtp` (hi-res bitmap test card),
  `JumpingJack2.gtp`, `TetrisPlus2.gtp` (colour + YM2149 remakes),
  `FlappyBird2.gtp` and `JetpackJoyride.gtp` (original 2.0 arcade games), and
  a separate **`SOFTWARE 2.0/`** folder with the 2.0-only programs (`AYTEST.GTP`,
  `BitmapDemo.gtp`, `FlappyBird2.gtp`, `JetpackJoyride.gtp`, `JumpingJack2.gtp`,
  `TetrisPlus2.gtp`).

So no local server or Python is needed:
1. Plug in the RP2040-Zero.
2. Open **`INDEX.HTM`** from the `GALAKSIJA2` drive in **Chrome, Chromium
   or Edge** (Web Serial works from `file://` in Chrome/Edge).
3. It auto-connects if browser permission was already granted; otherwise
   click the TV screen and pick the `Galaksija 2.0` serial port. The TV
   overlay and lower status line show whether you need to connect, are
   connecting, or are live.
4. The board boots directly to the original Galaksija `@'READY` prompt (no
   boot animation), just like real Galaksija 2.0 hardware.

For development, the same web app also works over localhost:

```bash
cd ~/Code/galaksija-2/web
python3 -m http.server 8000
# open http://localhost:8000
```

The drive image is generated from `web/` by `python3 tools/make_webimg.py`
(rebuild firmware after changing web files).

### Loading software (.GTP)

Use the **Load .GTP** button in the web client and pick a Galaksija tape
program (`.GTP`) — or pick one from the **`GALAKSIJA2/SOFTWARE/`** folder on
the RP2040's own USB drive (57 classic programs included, e.g.
`TetrisPlus.gtp`, `PacManPlus.gtp`, `ManicMiner.gtp`, `GalaktickiRat.gtp`,
`JumpingJack.gtp`, `InspektorSpiridon.gtp`, `SuperSah.gtp`, ... plus
`AYTEST.GTP` (YM2149 test tone), **`BitmapDemo.gtp`** (hi-res 256×208 bitmap
checkerboard/colour bands/title; BRK exits), **`JumpingJack2.gtp`** (row
colours, tricolour Jack, 3-channel music + SFX), **`TetrisPlus2.gtp`**
(Tetris Plus with solid fixed colour per piece, Korobeiniki/Tetris-theme
3-channel music, and move/rotate/drop/lock/line/game-over sound effects) and
**`FlappyBird2.gtp`** (original 2.0 Flappy Bird: block-graphics
colour playfield, SPACE/Up flap, YM2149 SFX) and **`JetpackJoyride.gtp`**
(original 2.0 Jetpack Joyride-style game: lab playfield with hazard floor,
ceiling/floor electric zappers and a jetpack Barry sprite; hold SPACE/Up to
thrust, dodge zappers, collect coins, YM2149 engine/SFX)).
The browser parses the GTP blocks (name block + load/start address + data),
shows a progress bar/percentage in the lower status panel while streaming the
bytes to the RP2040 via `CMD_WRITE_MEM` (1024-byte chunks with ACKs), injects
them into emulated RAM, then sends `CMD_WARM_START` (jumps to
BASIC warm start `0x0317`). The loader clears the screen and resets the
cursor, so a single fresh `READY` prompt appears at the top;
type **`RUN`** and press **Enter** (most games are BASIC programs with
machine code attached; a few machine-code-only programs may need their own
entry command). Original Galaksija 1 software runs in the same original
memory map.

### Keyboard mapping

| PC | Galaksija |
|---|---|
| `A-Z` (either case) | A-Z (Galaksija 1 has no lowercase) |
| `0-9` | 0-9 |
| `; : , = . /` and shifted `! " # $ % & ( ) + * < - > ? _` | original symbol keys |
| `Enter` | RET |
| `Backspace` or `←` | left arrow (delete char) |
| `↑ ↓ →` | arrow keys |
| `Esc` | BRK (break program) |
| `Delete` | DEL |
| `Insert` | REPT (autorepeat) |
| `F1` | LIST/STOP |
| `Alt+C / S / Z / X` (or type č ć š ž) | Ć / Š / Ž / Č (via Shift) |

The **Reset machine** button sends a hard reset to the RP2040 emulator.

## Project layout

```
firmware/
  CMakeLists.txt
  src/main.c            USB CDC protocol + dual-core glue
  src/emu.c/.h          Galaksija 1 memory map, keyboard, 50 Hz frames
  src/roms.h            embedded ROM A/B + 8x13 font (from assets/)
  src/romc.h            embedded ROM C 8 KB image (generated by tools/make_romc.py)
  src/z80.c/.h          MIT Z80 core (superzazu/z80)
  src/usb_descriptors.c
  src/tusb_config.h
  src/msc_disk.c        read-only USB drive callbacks
  src/webimg.h          320 KiB FAT12 image (generated)
web/
  index.html            EI Niš "Spektra Kolor" TV UI
  app.js                Web Serial protocol, key mapping, renderer
  fontdata.js           base64 font (works from file://)
  font8.bin             128 glyphs x 13 rows, 1 bpp
  README.txt            instructions shown on the USB drive
tools/
  make_webimg.py        builds assets/web.img + firmware/src/webimg.h
  make_romc.py          builds assets/rom_c.bin + firmware/src/romc.h (ROM C)
  make_flappy.py        builds assets/software/FlappyBird2.gtp
  make_jetpack.py       builds assets/software/JetpackJoyride.gtp
  make_bitmap_demo.py   builds assets/software/BitmapDemo.gtp (stdlib only)
  web_audio_test.js     headless Chromium/Brave file:// AudioWorklet check
  hw_smoke.py           end-to-end hardware smoke test over USB CDC
assets/
  rom_a.bin, rom_b.bin, rom_c.bin, font8.bin, web.img
galaksija2.uf2          built firmware
```

## Credits and sources

This project builds on the work of the Galaksija and retro-computing community.
None of these people or projects are affiliated with this repository; their
work and licenses remain their own.

**Special thanks to Voja Antonić — the legend behind Galaksija.**

### Original Galaksija

- **Galaksija** computer (1983), ROM A/B and Galaksija BASIC — designed by
  **Voja Antonić**. Galaksija Plus ROM-C and the original monitor source are
  from the Galaksija community archives.
- **ROM A / ROM B binaries** (`assets/rom_a.bin`, `assets/rom_b.bin`) were
  extracted from the ROM images in
  [MiSTer-devel/Galaksija_MiSTer](https://github.com/MiSTer-devel/Galaksija_MiSTer)
  (`roms/ROM1.hex`, `roms/ROM2.hex`).
- **8x13 character glyph data** (`web/font8.bin`, `assets/font8.bin`) comes
  from the `FONT8_1bit` table in
  [rpsubc8/ESP32TinyGalaksija](https://github.com/rpsubc8/ESP32TinyGalaksija)
  (derived from the original Galaksija character ROM).

### Classic games / software

- The **57 classic `.gtp` programs** in `assets/software/` (Arcade, MiscGames,
  Misc and Plus collections, unpacked from 56 archive ZIPs) were downloaded
  from the **RetroSpec — ex-YU Računalniška Scena** Galaksija software archive
  maintained by **Tomaž Šolc ("Tomcat")**:
  - <https://retrospec.elite.org/users/tomcat/yu/Galaksija_list.php>
  - mirror: <http://retrospec.sgn.net/users/tomcat/yu/Galaksija_list.php>
  - archives: `https://retrospec.elite.org/users/tomcat/yu/Galaksija/<collection>/<title>.zip`
- Each classic program keeps its original bytes; original authors and notices
  are credited in the programs' own title/help screens (for example
  `TetrisPlus.gtp` is **Tetris Plus**, “PROGRAM BY DRAGOLJUB OBRADOVIĆ”,
  21.7.1988).
- `TetrisPlus2.gtp` is a modified version of **Tetris Plus** (Dragoljub
  Obradivić, 1988) with Galaksija 2.0 colour/sound additions;
  `JumpingJack2.gtp` is a modified version of **Jumping Jack** from the archive
  with Galaksija 2.0 colour/sound additions. `AYTEST.GTP` was written for this
  project as a YM2149 test tone. `BitmapDemo.gtp` is an original hi-res
  bitmap test card written for this project (`tools/make_bitmap_demo.py`).
  `FlappyBird2.gtp` and `JetpackJoyride.gtp` are original Galaksija 2.0 games
  written for this project (source/build: `tools/make_flappy.py` and
  `tools/make_jetpack.py`).

### Projects and libraries used / referenced

- **[superzazu/z80](https://github.com/superzazu/z80)** — MIT-licensed Z80
  emulator core in C99 (`firmware/src/z80.c/.h`).
- **[Raspberry Pi Pico SDK 2.2.0](https://github.com/raspberrypi/pico-sdk)** —
  BSD-3-Clause SDK used to build the RP2040 firmware.
- **[TinyUSB](https://github.com/hathach/tinyusb)** — MIT-licensed USB device
  stack (CDC + Mass Storage) pulled in through the Pico SDK.
- **[DigitalVS/Galaksija-Resources](https://github.com/DigitalVS/Galaksija-Resources)**
  — MIT, by Vitomir Spasojević (DigitalVS): ROM A/B sources, character
  generator data, `Bin2Gtp` by **Tomaž Šolc**, Galaksija Monitor by **Voja
  Antonić** (disassembler work in that repo), and the **G2024 YM2149** sound
  expansion documentation used as the port/clock reference.
- **[MiSTer-devel/Galaksija_MiSTer](https://github.com/MiSTer-devel/Galaksija_MiSTer)**
  — MIT, FPGA Galaksija core by **Hrvoje Čavrak**, originally ported from the
  MiST core by **Gehstock**; used as a ROM/reference source.
- **[rpsubc8/ESP32TinyGalaksija](https://github.com/rpsubc8/ESP32TinyGalaksija)**
  — ESP32 Galaksija emulator by rpsubc8, based on the x86 emulator by
  **Miodrag Jevremović, Tomaž Šolc and Peter Bakota**; used as a font/emulator
  reference.
- **[nikp123/Galaksija-Emulator](https://github.com/nikp123/Galaksija-Emulator)**
  — WTFPL Galaksija emulator by nikp123 (mostly rewritten from
  [emulator.galaksija.org](https://emulator.galaksija.org/)); used as an
  emulator-behaviour reference.
- **[SkoolKit](https://skoolkit.ca)** by **Richard Dymond** — GPL-3.0-or-later
  Z80 assembler/disassembler used locally as a build-time tool to prepare the
  `TetrisPlus2.gtp` and `JumpingJack2.gtp` patches (not redistributed here).
- **Galaksija community**: [galaksija.org](http://galaksija.org/) forum and
  [galaksija.net](http://galaksija.net/) / RetroSpec archives for keeping the
  original software and documentation available.

## Tests

```bash
./tests/run.sh
```

Builds the real machine core (`firmware/src/emu.c`, `z80.c`, `ay.c`) on the
host with `cc` — no Pico SDK, no board — and runs the R13 suite: boot to
`@'READY`, BASIC `PRINT 1+1`, load/run `TetrisPlus2.gtp`, load/run the classic
`Asteroidi.gtp`, load/run/play/exit `FlappyBird2.gtp` and
`JetpackJoyride.gtp`, colour conformance (port `0x80` + the three attribute
planes) and sound conformance (Z80 code writing YM2149 ports `0x00/0x01`).

The suite also covers ROM C: mapping at `0x8000`, the port `0x82` boot
overlay, graphics keyword/handler tables, and BASIC `SOUND`/`PLAY` registers
/audio plus `COLOR`/`PLOT`/`LINE`/`CIRCLE`/`HIRES`/`PIXEL` drawing. The script
emits six Z80 conformance programs as `.gtp` files (`conf_colour.gtp`,
`conf_sound.gtp`,
`conf_romc.gtp`, `conf_gfx.gtp`, `conf_disk.gtp`, `conf_bitmap.gtp`). Copy one
to the `GALAKSIJA2` drive, load it with **Load .GTP**, then type
`A=USR(12288)` (colour), `A=USR(12544)` (sound), `A=USR(12800)` (ROM C),
`A=USR(13056)` (ROM C graphics), `A=USR(13312)` (flash disk) or
`A=USR(13568)` (hi-res bitmap) to run the same test on real hardware.

## Rebuild

Uses pico-sdk 2.2.0 and arm-none-eabi-gcc (in this session the toolchain is
in `/tmp/opencode/fm1build`):

```bash
export PATH=/tmp/opencode/fm1build/tc/usr/bin:$PATH
export PICO_SDK_PATH=/tmp/opencode/fm1build/sdk
python3 tools/make_romc.py            # after any ROM C source change
python3 tools/make_manual.py          # after docs/PROGRAMMING.sr.md change
python3 tools/make_webimg.py          # after any web/ change
cmake -S firmware -B /tmp/opencode/galaksija2-build -G Ninja -DPICO_BOARD=pico
ninja -C /tmp/opencode/galaksija2-build
cp /tmp/opencode/galaksija2-build/galaksija2.uf2 .
```

## USB protocol (v1)

Frames: `A5 5A type len_lo len_hi payload... checksum`
(checksum = sum of `type`, both length bytes and payload, mod 256).

- `0x01 KEY` (2 bytes): `[key_code 1..53, down 0/1]` PC → RP2040
- `0x02 RESET` (0 bytes) PC → RP2040
- `0x04 WRITE_MEM` (2..1026 bytes): `[addr_lo, addr_hi, data...]` PC → RP2040
- `0x05 WARM_START` (0 bytes) PC → RP2040: clear screen/cursor and jump to
  BASIC warm start
- `0x81 SCREEN` (512 bytes) legacy mono frame
- `0x82 VIDEO` (2049 bytes) RP2040 → PC: 512 chars (`0x2800..0x29FF`),
  512 primary attributes (`0xE000..0xE1FF`), 512 secondary attributes
  (`0xE200..0xE3FF`), 512 tertiary attributes (`0xE400..0xE5FF`), 1 flags byte
  (bit 0 = colour mode, bit 1 = 3-band fg, bit 2 = right-half override,
  bit 3 = hi-res bitmap mode)
- `0x83 ACK` (1 byte, 0 = ok) RP2040 → PC after each memory write
- `0x84 AUDIO` (even length) RP2040 → PC: signed 16-bit LE mono PCM, 22050 Hz
- `0x85 BITMAP` (6656 bytes) RP2040 → PC: hi-res bitmap RAM (sent when bitmap
  mode is active and bitmap RAM changed)
