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
  storage, real keyboard and a 4:3 video output.
- **R4 — Keep transport separate from the machine.** USB CDC protocol, USB MSC
  `GALAKSIJA2` drive, browser TV/CRT UI, Web Serial and host direct memory
  injection are emulator/dev transport only. They are not part of the
  Galaksija 2.0 hardware contract.
- **R5 — No emulator-only shortcuts for 2.0 features.** A 2.0 program must be
  able to use the feature through the documented machine interface (ports,
  memory, ROM calls, sound chip registers, storage API). Host-side effects
  cannot be the only implementation.
- **R6 — Collision-free extensions.** New ports/memory/banks must not collide
  with any original Galaksija address (including the full 54 KB RAM range).
  The 1.5 KB of colour attribute RAM (primary/secondary/tertiary planes,
  currently `0xE000-0xE5FF`) must move to a collision-free I/O aperture
  (proposed: ports `0x81/0x82/0x83`) or equivalent banked scheme before the
  spec is frozen.
- **R7 — Video/colour contract.** Original mono 32×16 text / 64×48 block mode
  is preserved. Galaksija 2.0 colour mode is controlled by port `0x80` bit 0
  (colour enable, reset default `1`), bit 1 (3-band foreground mode, reset
  default `0`) and bit 2 (right-half foreground override, reset default `0`).
  Primary attributes use 512 bytes `(bg << 4) | fg_top` (reset `0x0F`);
  secondary plane uses 512 bytes `(fg_bottom << 4) | fg_middle` (reset `0xFF`),
  selecting glyph pixel rows 0–3 / 4–8 / 9–12 when bit 1 is set; tertiary plane
  uses 512 bytes low nibble = right-half foreground (reset `0x0F`), overriding
  glyph pixel columns 4–7 when bit 2 is set. Uses the fixed 16-colour "Jadran
  16" palette documented in `SPEC.md`. Hardware DAC/TFT palette must match the
  emulator.
- **R8 — Sound contract.** YM2149 (AY-3-8910-compatible register model) on
  ports `0x00`/`0xBE` (register select) and `0x01`/`0xBF` (data write),
  clocked at 3.072 MHz, with a small speaker/amp circuit on real hardware.
  Emulator implements the chip/ports and streams 22050 Hz PCM over USB
  (`RSP_AUDIO 0x84`); host audio is only the output path. BASIC 2.0
  `SOUND`/`PLAY` commands remain to be added to ROM.
- **R9 — Storage contract.** Original cassette interface is preserved. A
  Galaksija 2.0 instant-cassette flash disk (flash/EEPROM/SD on defined ports
  with ROM `SAVE`/`OLD`/`DIR`/`ERASE`) is defined so `.gtp` software loads on
  real hardware; the emulator implements the same interface. Browser `Load
  .GTP` is only a convenience path.
- **R10 — Boot animation status.** The 1986-style boot animation must either be
  formally declared an emulator/frontend splash (not a 2.0 hardware feature),
  or be implemented as a real Z80 Galaksija 2.0 ROM program using only spec
  ports/video, with period-realistic frame rate. If advertised as a 2.0
  feature, the Z80 ROM implementation is required.
- **R11 — ROM/BASIC 2.0.** Original ROM A stays untouched. 2.0 extensions
  (colour, graphics, sound, storage commands) live in a defined extra/banked
  ROM (ROM C or banked EPROM) with documented hooks, fitting period EPROM
  capacities.
- **R12 — Keyboard.** The 54-key matrix remains the hardware standard. PS/2 or
  USB keyboard interfaces in any hardware/emulator build map to the same
  matrix codes.
- **R13 — Conformance and regression.** Each extension ships with a small Z80
  conformance program runnable in the emulator and on real hardware. A
  Galaksija 1 regression suite (boot to READY, BASIC commands, `.gtp` load/run)
  is maintained. No feature is complete without a spec update and check.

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

1. **R6 — Attribute aperture:** currently at `0xE000-0xE5FF` (3 planes); must move to the
   collision-free I/O port aperture and update the emulator.
2. **R10 — Boot animation:** currently RP2040 native C (`bootanim.c`); decide
   frontend-only declaration vs Z80 2.0 boot ROM implementation.
3. **R8 — Sound:** low-level YM2149 ports/chip emulation + host PCM playback
   implemented; BASIC 2.0 `SOUND`/`PLAY` commands and conformance tone ROM
   still pending.
4. **R9 — Storage:** host injection exists; defined 2.0 flash-disk ports/ROM
   API not yet implemented.
5. **R11 — BASIC 2.0 ROM:** not implemented yet.
6. **R13 — Conformance/regression ROMs:** not yet added.
