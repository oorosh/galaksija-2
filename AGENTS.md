# AGENTS.md — Galaksija 2.0 (RP2040 USB emulator)

## Read first
- `docs/REQUIREMENTS.md` and `docs/SPEC.md` are binding; `docs/PROGRAMMING.md`
  (English) and `docs/PROGRAMMING.sr.md` (Serbian, source of the HTML manual)
  must be updated with any new hardware-visible API. `tools/make_manual.py`
  converts the Serbian markdown to `web/PROGRAMMING.HTML`. This emulator is
  the **reference implementation** for an imaginary real Galaksija 2.0.
- Rule: Galaksija 1 compatibility is absolute. Any hardware-visible addition
  must be implementable on Z80/EPROM/TTL-class hardware and live behind new
  ports/banks/ROM — never by repurposing original addresses or ROM.
- Emulator transport (USB CDC, USB MSC drive/web app, CRT styling, host `.GTP`
  injection/warm-start) is **not** part of the hardware contract.

## Layout / ownership
- `firmware/src/emu.c/.h`: Z80 machine core (memory, keyboard, video/attrs,
  ports). Keep hardware logic here, separate from frontend/USB code.
- `firmware/src/ay.c/.h`: YM2149 PSG (clock 3.072 MHz; ports `0x00/0xBE`
  register select, `0x01/0xBF` data write). `ay_render()` produces 441
  samples/frame at 22050 Hz; core1 pushes to `audio_ring`, core0 streams
  `RSP_AUDIO 0x84`; web plays via WebAudio (needs a user gesture once).
- `firmware/src/main.c`: core0 USB CDC protocol + core1 boot animation /
  emulator frames / shared screen mailbox.
- `firmware/src/bootanim.c`: RP2040-native boot splash. It is a frontend
  splash only (declared so in `docs/SPEC.md`), not a 2.0 hardware feature; a
  real 2.0 board boots straight to ROM A `@'READY`.
- `firmware/src/led.c`, `pio/ws2812.pio`: onboard GP16 WS2812 status LED (PIO1).
  Do not use GP16/PIO1 elsewhere.
- `web/`: EI Niš-style CRT web app. Served both from localhost and directly
  from the RP2040 USB drive (`file://`; no fetch of local files; font is
  embedded in `fontdata.js`, load it before `app.js`).
- `assets/software/*.gtp`: classic programs included on the USB drive.
- `firmware/src/webimg.h` is generated from `web/` + `assets/software/` by
  `python3 tools/make_webimg.py`; never hand-edit it. `assets/web.img` is the
  same 512 KiB FAT12 image (`fsck.fat -n assets/web.img` must pass).

## Build (toolchain may be gone after reboot)
Current toolchain/sdk live in `/tmp/opencode/fm1build` (pico-sdk 2.2.0 +
TinyUSB submodule + arm-none-eabi-gcc 16.2.0). If missing, re-provision them.
```bash
export PATH=/tmp/opencode/fm1build/tc/usr/bin:$PATH
export PICO_SDK_PATH=/tmp/opencode/fm1build/sdk
python3 tools/make_manual.py          # after editing docs/PROGRAMMING.md
python3 tools/make_webimg.py          # ALWAYS after editing web/ or software/
cmake -S firmware -B /tmp/opencode/galaksija2-build -G Ninja -DPICO_BOARD=pico
ninja -C /tmp/opencode/galaksija2-build
cp /tmp/opencode/galaksija2-build/galaksija2.uf2 .
```
- After web/app changes also do `node --check web/app.js`.
- Rebuilding `webimg.h` changes the embedded USB drive; firmware must be
  rebuilt and **reflashed** for drive/web updates to reach the board.
- Flashing is physical only: hold BOOT + tap RESET (or hold BOOT while
  plugging USB) → `RPI-RP2` mounts → copy `galaksija2.uf2`. There is no
  reset-to-bootloader command from this firmware.

## Current machine facts (don't re-derive)
- Z80A 3.072 MHz, 50 Hz IRQ = 61440 T-states/frame (`emu.c`; cycle compare uses
  signed wrap for 32-bit `cyc`). Original ROM A/B at `0x0000/0x1000`, keyboard
  `0x2000+code`, screen RAM `0x2800-0x29FF`, original base RAM `0x2800-0x3FFF`
  (6 KB); Galaksija 2.0 standard configuration has 16 KB total SRAM at
  `0x2800-0x67FF`.
- Colour mode: port `0x80` bit 0 = colour (reset `1`), bit 1 = 3-band fg
  (reset `0`), bit 2 = right-half fg override (reset `0`). Primary attrs at
  `0xE000-0xE1FF`: `(bg<<4)|fg_top`, reset `0x0F`; secondary at
  `0xE200-0xE3FF`: `(fg_bottom<<4)|fg_middle`, reset `0xFF`; tertiary at
  `0xE400-0xE5FF`: low nibble = right-half (glyph columns 4-7) fg, reset
  `0x0F`. Bit 1 selects top/middle/bottom rows 0-3/4-8/9-12; bit 2 overrides
  right-half columns. **Decided:** this `0xE000-0xE5FF` aperture is normative
  (16 KB spec RAM ends at `0x67FF`); no port aperture, do not migrate it.
- **ROM A IRQ handler ends with `JP (IY)`**; IY is reserved (`0x00FD`) and must
  never be clobbered by Z80 hooks/programs running with interrupts enabled.
- Warm start after loading memory = `PC = 0x0317`. Loaded programs still need
  the user to type `RUN` + Enter.
- Boot animation only starts when host CDC connects; Reset replays it.
- LED states: blue breathing = no CDC host; rainbow = boot animation; green =
  emulator running; yellow blink = `.GTP` loading.

## USB CDC protocol (v1)
Frame `A5 5A | type | len_lo len_hi | payload | sum(type+len+payload)`:
- PC→dev: `0x01 KEY` `[code 1..53, down]`, `0x02 RESET`, `0x03 COLOR_DEMO`
  (button removed), `0x04 WRITE_MEM` `[addr_lo,addr_hi,data≤128]` (ACKed),
  `0x05 WARM_START` (ACKed).
- dev→PC: `0x81 SCREEN` (512 legacy), `0x82 VIDEO` (2049 = 512 chars + 3×512
  attr planes + flags bit0 colour/bit1 3-band/bit2 right-half fg), `0x83 ACK`
  (1 byte), `0x84 AUDIO` (signed 16-bit LE mono PCM, 22050 Hz, up to 441
  samples/frame). Toggle LED state uses `boot_state`.
- Enumeration: CDC serial `/dev/ttyACM0` + read-only MSC drive `GALAKSIJA2`
  (512 KiB FAT12, web app + `SOFTWARE/` 60 GTPs with LFN: 57 classics plus
  `AYTEST.GTP`, `JumpingJack2.gtp`, `TetrisPlus2.gtp`; also `SOFTWARE 2.0/`
  with the three 2.0-only programs).
- Web `Load .GTP` parser supports modern multi-block and legacy single-block
  formats; checksum-only blocks allowed (dummy byte optional). Warm-start ACK
  was a past bug — keep ACKing both `WRITE_MEM` and `WARM_START`.

## Verification
- `./tests/run.sh` builds the real machine core (`emu.c`/`z80.c`/`ay.c`) on the
  host with `cc` (no Pico SDK) and runs the R13 regression + conformance suite:
  boot to READY, `PRINT 1+1`, load/run `TetrisPlus2.gtp`, load/run the classic
  `Asteroidi.gtp`, colour conformance (port `0x80` + three attribute planes)
  and sound conformance (Z80 writing YM2149 ports `0x00/0x01` -> non-silent
  PCM). Run it before every commit that touches `firmware/src/`.
- The same script writes `conf_colour.gtp` / `conf_sound.gtp` (Z80 conformance
  programs) into the temp build dir; copy one to the `GALAKSIJA2` drive, load
  it with **Load .GTP**, then type `A=USR(12288)` (colour) or `A=USR(12544)`
  (sound) to run it on real hardware.
- Other checks: `fsck.fat -n assets/web.img`, `node --check web/app.js`,
  rebuild cleanly.
- Useful hardware checks: `lsusb | grep 2e8a`, drive mounts `GALAKSIJA2`,
  `/dev/ttyACM0`; reading CDC frames with pyserial should yield `0x82` video
  (512-byte screen row 0 starts `@'READY` after boot).
- When adding hardware-visible features: update `docs/SPEC.md` and
  `docs/REQUIREMENTS.md` first, add a Z80 conformance program to
  `tests/host_test.c` (`conf_*` + a check), and keep the Galaksija 1
  regression checks green.
