# Galaksija 2.0 — Project Requirements

Galaksija 2.0 is a fictional 1986 Yugoslav successor to the Galaksija, developed
first as a reference emulator on RP2040. The emulator doubles as the executable
specification: any software written for it should also run on a real hardware
build of the imaginary Galaksija 2.0.

Detailed hardware/register decisions live in `docs/SPEC.md`.

## Product requirements

- **R1 — Galaksija 1 compatibility.** Original Galaksija 1 ROM A/B, memory map
  (`0x0000-0xFFFF`), base RAM at `0x2800-0x3FFF`, video RAM `0x2800-0x29FF`,
  54-key keyboard matrix at `0x2000`, 50 Hz interrupt and 3.072 MHz Z80A timing
  stay unchanged. Existing Galaksija 1 software and `.gtp` programs must run
  without modification. The realistic 1986 Galaksija 2.0 configuration has
  **16 KB total SRAM** at `0x2800-0x67FF` (the unchanged 6 KB base plus 10 KB
  expansion in the original expansion area), built from period parts (e.g.
  two 6264 or one 62256); no larger memory option is required in the spec.
- **R2 — Emulator as reference implementation.** Every Galaksija 2.0 feature
  must have a hardware-facing definition first: memory/ports, registers,
  reset state, timing, palette/sound values and ROM entry points.
- **R3 — Hardware realizability.** Every 2.0 extension must be implementable on
  period-plausible real hardware: Z80A, EPROM/SRAM, 74-series TTL/GAL/CPLD,
  discrete video/attribute logic, YM2149/AY-3-8910 sound, flash/EEPROM/SD
  storage, real keyboard and a 4:3 video output. The hardware build must
  decode I/O ports on `A7–A0` only, return `0xFF` on unmapped reads (bus
  pull-ups), preset the port `0x80`/`0x82` reset latches, arbitrate CPU/video
  SRAM access, and buffer/stall storage writes and commits (see `SPEC.md` §8).
- **R4 — Keep transport separate from the machine.** USB CDC protocol, USB MSC
  `GALAKSIJA2` drive, browser TV/CRT UI, Web Serial and host direct memory
  injection are emulator/dev transport only. They are not part of the
  Galaksija 2.0 hardware contract.
- **R5 — No emulator-only shortcuts for 2.0 features.** A 2.0 program must be
  able to use the feature through the documented machine interface (ports,
  memory, ROM calls, sound chip registers, storage API). Host-side effects
  cannot be the only implementation.
- **R6 — Collision-free extensions.** New ports/memory/banks must not collide
  with the Galaksija 2.0 machine's address map. The video board's 8 KB SRAM
  aperture at `0xE000-0xFFFF` holds the 1.5 KB colour attribute RAM
  (primary/secondary/tertiary planes at `0xE000-0xE5FF`) and the 6,656-byte
  hi-res bitmap RAM (`0xE600-0xFFFF`); this is the **normative** aperture.
  The 2.0 machine has 16 KB SRAM at `0x2800-0x67FF`, so the range is free,
  and hardware decoding the video board there must exclude it from RAM
  chip-select on any larger memory fit. The original 54 KB Galaksija 1
  expansion is not part of the 2.0 configuration.
- **R7 — Video/colour contract.** Original mono 32×16 text / 64×48 block mode
  is preserved. Galaksija 2.0 colour mode is controlled by port `0x80` bit 0
  (colour enable, reset default `1`), bit 1 (3-band foreground mode, reset
  default `0`), bit 2 (right-half foreground override, reset default `0`) and
  bit 3 (hi-res bitmap mode, reset default `0`; reads return bits 0–3).
  Primary attributes use 512 bytes `(bg << 4) | fg_top` (reset `0x0F`);
  secondary plane uses 512 bytes `(fg_bottom << 4) | fg_middle` (reset `0xFF`),
  selecting glyph pixel rows 0–3 / 4–8 / 9–12 when bit 1 is set; tertiary plane
  uses 512 bytes low nibble = right-half foreground (reset `0x0F`), overriding
  glyph pixel columns 4–7 when bit 2 is set. Hi-res bitmap mode displays a
  256×208 1-bpp bitmap in 6,656 bytes at `0xE600-0xFFFF` (32 bytes/row,
  MSB = leftmost pixel, reset all `0x00`), coloured by the primary attribute
  cell `(bg, fg)` (bits 1–2 ignored). Uses the fixed 16-colour "Jadran
  16" palette documented in `SPEC.md`. Hardware DAC/TFT palette must match the
  emulator. Reset defaults (port `0x80 = 1`, attrs `0x0F`/`0xFF`/`0x0F`,
  bitmap `0x00`) are written by ROM C cold boot, so ordinary SRAM power-up
  contents do not matter.
- **R8 — Sound contract.** YM2149 (AY-3-8910-compatible register model) on
  ports `0x00`/`0xBE` (register select) and `0x01`/`0xBF` (data write),
  clocked at 3.072 MHz, with a small speaker/amp circuit on real hardware.
  Emulator implements the chip/ports and streams 22050 Hz PCM over USB
  (`RSP_AUDIO 0x84`); host audio is only the output path. BASIC 2.0
  `SOUND reg,data` (raw YM2149 register write) and `PLAY
  channel,note,duration` (channel 0–2, MIDI note 31–95, 50 Hz ticks, mutes
  after duration) are implemented in ROM C.
- **R9 — Storage contract.** Original cassette interface (`SAVE`/`OLD`) is
  preserved. A Galaksija 2.0 flash/EEPROM disk is exposed on I/O ports
  `0x84–0x88` (data with auto-increment, offset, sector L/H, command/status;
  up to 512 KB addressable, 64 KB reference image in `emu.c`) with ROM C
  commands `DSAVE`/`DLOAD`/`DIR`/`ERASE` using a 32-entry flat directory in
  sectors 0–1. On the RP2040 reference firmware the 64 KB image persists in
  the last 64 KB of flash on `0x02` commit and is loaded at boot (host builds
  keep it in RAM). Browser `Load .GTP` is only a convenience path.
- **R10 — No boot animation.** There is no boot animation or frontend
  splash. Both the emulator and a real 2.0 board boot straight into ROM A and
  show the original `@'READY` prompt; video output is the machine's screen
  and attribute RAM unchanged. Any future boot animation must be a real Z80
  ROM program using only spec ports/video/attributes with a period-realistic
  frame rate.
- **R11 — ROM/BASIC 2.0.** Original ROM A/B stay untouched. 2.0 extensions
  live in an 8 KB period EPROM **ROM C** at `0x8000–0x9FFF` with documented
  hooks: port `0x82` bit 0 (reset `1`) overlays ROM C's first 4 KB at
  `0x0000–0x0FFF` for cold boot; ROM C init clears the overlay, sets
  port `0x80 = 1` and the video attribute/bitmap reset defaults, initialises
  ROM B and redirects the RAM BASIC command link at `0x2BA9` to its
  dispatcher, which chains to ROM B for unknown keywords. Implemented:
  `SOUND`/`PLAY` (R8), `COLOR`, `PLOT`, `LINE`, `CIRCLE` (colour + 64×48
  block graphics, switching to hi-res pixel coordinates while bitmap mode
  is active), `HIRES` and `PIXEL` (hi-res bitmap mode), and `DSAVE`,
  `DLOAD`, `DIR`, `ERASE` (R9 flash disk).
- **R12 — Keyboard.** The 54-key matrix remains the hardware standard. PS/2 or
  USB keyboard interfaces in any hardware/emulator build map to the same
  matrix codes.
- **R13 — Conformance and regression.** Each extension ships with a small Z80
  conformance program runnable in the emulator and on real hardware. A
  Galaksija 1 regression suite (boot to READY, BASIC commands, `.gtp` load/run)
  is maintained. No feature is complete without a spec update and check.
  The suite and the conformance programs live in `tests/`
  (`./tests/run.sh`); the programs are emitted as `.gtp` files so the same
  code can be run on the board.

## Dev workflow requirements

- Update `docs/SPEC.md` before implementing a hardware-visible change.
- Keep emulator core (`firmware/src/emu.c`) separated from frontend/protocol
  code (`main.c`, USB descriptors, web app) so the same machine core can run
  behind other transports/boards.
- Rebuild the self-contained web image (`tools/make_webimg.py`) after web
  changes so the RP2040 USB drive stays in sync.
- Keep the project usable on Windows/Linux/macOS via the `GALAKSIJA2` USB
  drive + Chrome/Edge Web Serial path, as well as the localhost dev server.

## Current compliance gaps (to resolve)

None — all documented v1 requirements (R1–R13) are implemented in the
reference emulator. R13 remains a standing rule: every new extension adds
its own conformance program and keeps the suite green.

Resolved: R3 (real-hardware build requirements documented in `SPEC.md` §8;
ROM C initializes video RAM defaults), R6 (attribute aperture stays at
`0xE000-0xE5FF`, normative), R8
(YM2149 chip/ports, host PCM, BASIC `SOUND`/`PLAY` in ROM C, tone/noise
conformance tests), R7 (text/colour + 3-band/right-half + hi-res bitmap mode
at `0xE600-0xFFFF`), R9 (flash-disk ports `0x84–0x88`, 64 KB reference disk,
flat 32-entry directory, conformance test), R10 (no boot animation; boots
straight to `@'READY`), R11 (ROM C at `0x8000-0x9FFF`, port `0x82` overlay,
command link `0x2BA9`, `SOUND`/`PLAY`, colour/block graphics, and
`DSAVE`/`DLOAD`/`DIR`/`ERASE`) and R13 (host regression suite plus Z80
conformance programs for colour, sound, ROM C, ROM C graphics, storage and
hi-res bitmap in `tests/`).
