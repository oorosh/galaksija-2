# Galaksija 2.0 — Hardware Contract (draft)

The emulator is the **reference implementation** for an imaginary 1986
Yugoslav successor to the Galaksija. Anything presented as a Galaksija 2.0
*feature* must be implementable on real hardware (Z80 + EPROM + SRAM + TTL/
gal + video/sound/storage hardware) and visible to software through the
defined machine interface. Emulator-only conveniences must not leak into the
hardware spec.

## Golden rules

1. **Galaksija 1 compatibility is absolute.** Original ROM A/B, original memory
   map, 6 KB base RAM at `0x2800-0x3FFF`, 54-key keyboard matrix at `0x2000`,
   screen RAM at `0x2800-0x29FF`, 50 Hz frame interrupt, cassette I/O and
   Z80A @ 3.072 MHz behavior stay unchanged. Old software must run without
   modification.
2. **Extensions are opt-in and live behind new ports / banked ROM / defined
   hardware**, never by repurposing original addresses or ROM contents.
3. **Every feature is specified before it is emulated.** One document entry
   defines registers, memory map, timing, reset values and palette values.
4. **Software drives hardware, not the emulator host.** Host-side shortcuts
   (host writing emulated RAM, host warm-start) are convenience/transport
   only; a real machine must have a defined way to do the same thing.
5. **Conformance checks:** each extension gets a small Z80 test program/ROM
   that runs in the emulator and on real hardware.

## Emulator transport vs hardware (not part of the 2.0 machine spec)

These exist only to make the RP2040 act as a USB TV for development:

- USB CDC protocol (video/keyboard frames, ACK, memory-write/warm-start)
- USB Mass Storage `GALAKSIJA2` drive with web app and `SOFTWARE/`
- Browser CRT/TV styling, static screen, palette rendering
- `Load .GTP` host injection and direct warm-start
- Rainbow tinting of the ROM's `@'READY` prompt (currently frontend styling
  of row 0 cols 0-6; a real 2.0 boot ROM would preload those attribute bytes)

On real hardware these are replaced by a real PAL/VGA/TFT video circuit, a
real keyboard, real cassette/flash storage and the 2.0 ROM.

## Base machine (unchanged Galaksija 1)

| Item | Spec |
|---|---|
| CPU | Zilog Z80A @ 3.072 MHz (6.144 MHz crystal / 2) |
| ROM A | 4 KB at `0x0000-0x0FFF` (OS, video, Galaksija BASIC) |
| ROM B | 4 KB at `0x1000-0x1FFF` (optional: extra BASIC, assembler, monitor) |
| Peripherals | `0x2000-0x27FF` (keyboard matrix, latch, cassette comparator) |
| Base RAM | `0x2800-0x3FFF` (6 KB max base) |
| Video RAM | `0x2800-0x29FF` (512 chars, 32×16) |
| Display | 256×208 active pixels, 32×16 chars (8×13), 64×48 block graphics, 50 Hz, 4:3 PAL-like |
| Keyboard | 54-key matrix at `0x2000+code`, active-low bit 0 |
| Interrupt | 50 Hz frame IRQ (RST 38h / IM1) |

## Galaksija 2.0 standard configuration (1986)

The stock Galaksija 2.0 board keeps the original Galaksija 1 base map and
fits a period-realistic **16 KB total SRAM** (`0x2800-0x67FF`): the unchanged
6 KB Galaksija 1 base at `0x2800-0x3FFF` plus 10 KB in the original expansion
area at `0x4000-0x67FF`. Period parts: two 8K×8 SRAMs (6264-class) or one
32K×8 SRAM (62256-class) using half the chip; no larger memory expansion is
part of the 2.0 spec. Addresses `0x6800-0xDFFF` are unpopulated except for the
colour attribute planes at `0xE000-0xE5FF`; `0xE600-0xFFFF` is unpopulated.

## Galaksija 2.0 extensions (decided and implemented)

### 1. Colour mode (implemented in emulator)

- **Mode port `0x80`** (write-only latch, reset value `1`):
  - bit 0 = colour enable. Clear for legacy mono rendering.
  - bit 1 = **3-band foreground mode** ("tricolour cells"). Reset `0` so
    legacy 2.0 colour software is unchanged. Valid together with bit 0 = 1.
  - bit 2 = **right-half foreground override**. Reset `0`. When set (and
    bit 0 = 1), glyph pixel columns 4–7 (the right 4 px block column) use the
    foreground colour from the tertiary attribute plane instead of the band
    colour; columns 0–3 keep the bit 1 band colour (or `fg_top` if bit 1 = 0).
- **Palette**: fixed 16-colour "Jadran 16":
  `0 000A0D12, 1 1F4E9E, 2 A83232, 3 7D3C98, 4 2F7D4F, 5 1B7F8C, 6 B8861B,`
  `7 B8B0A0, 8 4A5362, 9 5B8CFF, 10 FF6B63, 11 D58AFF, 12 5FD98A,`
  `13 4FD8E5, 14 FFD166, 15 FFF4DC`. Hardware DAC/TFT must match these values.
- **Primary attributes**: 512 bytes at `0xE000-0xE1FF`, one per 8×13 character
  cell (row-major 32×16): `byte = (bg << 4) | fg_top`. Reset all `0x0F`.
- **Secondary band attributes**: 512 bytes at `0xE200-0xE3FF`, one per cell:
  `byte = (fg_bottom << 4) | fg_middle`. Reset all `0xFF`.
  When port `0x80` bit 1 = 0 every pixel row uses `fg_top` (plain 2-colour
  cell). When bit 1 = 1, glyph pixel rows 0–3 use `fg_top`, rows 4–8 use
  `fg_middle` and rows 9–12 use `fg_bottom`; background is always shared.
  This aligns with the 3 block-graphics rows per cell (a sprite character can
  be yellow head / red body / blue pants in one cell).
- **Tertiary right-half attributes**: 512 bytes at `0xE400-0xE5FF`, one per
  cell: low nibble = foreground colour for glyph pixel columns 4–7 (right
  half), high nibble reserved (write 0). Reset low nibble to `15` (`0x0F`).
  Used when port `0x80` bit 2 = 1; ignored otherwise. This lets a 2×3 block
  graphics cell split both vertically (3 bands) and horizontally (left/right
  halves) — e.g. a horizontal lying player with yellow head, red body, blue
  pants across two cells.
- **Attribute access address (decided):** the three attribute planes live at
  `0xE000-0xE5FF` as ordinary memory; this is the normative aperture, not a
  provisional window. The 2.0 machine has 16 KB SRAM at `0x2800-0x67FF`, so
  nothing else maps into `0xE000-0xE5FF` and attribute access needs no I/O
  cycles. Real hardware decodes `0xE000-0xE5FF` on the video board (three
  512-byte RAMs/latches behind the address decoder); if a builder fits more
  than the spec RAM, the RAM chip-select must exclude `0xE000-0xE5FF` so the
  aperture is collision-free by definition. A 54 KB Galaksija 1 memory
  expansion is not part of the Galaksija 2.0 configuration. The proposed
  port aperture (`0x81/0x82/0x83`) is rejected: it would slow every attribute
  write and force rewriting the existing 2.0 software for no gain on the
  spec machine. Software uses the documented plane addresses
  (`0xE000`/`0xE200`/`0xE400`).

### 2. Boot animation (frontend splash — not part of the 2.0 spec)

- The 1986-style 4-second animation (starfield, spiral, GALAKSIJA II,
  RAČUNAR U VAŠOJ KUĆI, 1986, LOADING BASIC bar, 16K OK) is rendered by RP2040
  native C in `firmware/src/bootanim.c` and is a **frontend/development
  splash only**. Like the CRT styling and the USB CDC/MSC transport, it is not
  a Galaksija 2.0 hardware feature and no software may depend on it.
- **Decision:** a real Galaksija 2.0 board boots straight into ROM A at
  `@'READY` with no animation. The splash is host-side presentation; it does
  not appear in the machine's port/memory map and is not loaded from ROM.
  If it is ever advertised as a 2.0 feature, it must first be implemented as
  a Z80 ROM program using only spec ports/attributes with a period-realistic
  frame rate.

### 3. Sound — YM2149 (low-level hardware implemented in emulator)

- **Chip:** Yamaha **YM2149** (AY-3-8910-compatible register model), clocked at
  **3.072 MHz** (same clock as the Z80 CPU, as in the Galaksija 2024 sound
  expansion; YM2149 is specified for this clock, AY-3-8910 is not).
- **I/O ports:**
  - `0x00` (alias `0xBE`): register select, write-only
  - `0x01` (alias `0xBF`): register data write (reads return `0xFF`)
  - These match the existing Galaksija 2024 YM2149 expansion / ROM-C
    (`$00/$01` and `$BE/$BF` aliases).
- **Registers:** standard AY-3-8910/YM2149 16-register map:
  R0/R1 tone A, R2/R3 tone B, R4/R5 tone C (12-bit period),
  R6 noise period (5-bit), R7 mixer (bits0-2 tone disable, bits3-5 noise
  disable), R8-R10 volume (bits0-3 volume, bit4 envelope), R11/R12 envelope
  period (16-bit), R13 envelope shape, R14/R15 I/O ports (stored, not wired).
- **Clock formulas:** tone f = clock/(16·TP); noise shift f = clock/(16·NP);
  envelope 32 half-steps, 8·EP clocks per step (ramp total 256·EP clocks).
  All registers reset to 0 (silent); envelope shape/timers re-init on R13.
- **Output:** mono analog sum of 3 channels -> 22050 Hz, 16-bit signed PCM
  streamed to the PC TV over USB (`RSP_AUDIO 0x84`). Real hardware uses the
  YM2149 analog outputs into a simple mixer/amplifier + speaker/line out; the
  emulator host audio path is transport only.
- **Still planned for BASIC 2.0 ROM:** `SOUND`/`PLAY` commands; until then
  Galaksija 1 ROM B's `OUT port,value` command drives the chip directly.

### 4. Storage / loading software (needs hardware interface)

- Original cassette interface remains for Galaksija 1 compatibility.
- For Galaksija 2.0, define a real storage standard (e.g. **Galaksija 2.0
  instant-cassette flash disk**: 512 KB SPI flash/EEPROM on defined I/O ports
  with ROM routines for `SAVE`/`OLD`/`DIR`/`ERASE`). Real hardware builders
  implement the same chip/ports.
- Emulator `Load .GTP` host injection is a development shortcut; the same
  programs must be loadable via the spec storage interface/ROM commands.

### 5. Keyboard / input

- Hardware spec stays the original 54-key matrix.
- PS/2/USB keyboard in a real 2.0 build must map to the same matrix codes;
  emulator key mapping is only one implementation.

### 6. ROM / BASIC 2.0

- Needs defined ROM budget (e.g. extra 4/8 KB ROM C or banked EPROM) and
  entry points for `COLOR`, `PLOT`, `SOUND`, storage commands.
- Original ROM A must remain untouched; 2.0 additions are separate ROM code
  called via documented hooks.

## Feature freeze checklist

- [x] Keep colour attribute planes at `0xE000-0xE5FF` as the normative memory aperture (16 KB spec RAM ends at `0x67FF`)
- [x] Put the Jadran 16 palette in the spec and ROM/hardware docs
- [x] Decide native splash vs real Z80 boot ROM animation (frontend splash only)
- [x] Define YM2149 ports/clock and implement emulation (BASIC SOUND/PLAY + conformance tone ROM still pending)
- [ ] Define flash-disk storage ports/ROM API and implement in emulator
- [ ] Define ROM C / bank mapping for BASIC 2.0 extensions
- [x] Add Galaksija 1 regression suite (boot, BASIC, real .GTP programs) — `tests/run.sh`
- [x] Add 2.0 conformance test ROM (colours, sound; storage/keyboard conformance ships with those features)
