GALAKSIJA 2.0 - RP2040 USB TV web app
=====================================

This USB drive is served by the RP2040-Zero itself (read-only FAT12 image).

How to use:
1. Open INDEX.HTM from this drive in Chrome, Chromium or Edge.
   (Web Serial works from file:// in Chrome/Edge; no server needed.)
2. The TV auto-connects if permission is already granted; otherwise click
   the TV screen and choose the Galaksija 2.0 serial port (COMx / ttyACM0).
3. The board boots directly to the original Galaksija 1 READY prompt (no boot
   animation). Old Galaksija 1 BASIC software runs unchanged.
   Galaksija 2.0 adds ROM C sound commands: SOUND reg,data (raw YM2149
   register write) and PLAY channel,note,duration (channel 0-2, MIDI 31-95,
   50 Hz ticks; mutes after duration), plus colour mode on port 0x80,
   attribute RAM 0xE000-0xE5FF, hi-res bitmap mode (port 0x80 bit 3,
   bitmap RAM 0xE600-0xFFFF; BASIC HIRES/PIXEL plus bitmap-mode PLOT/LINE/
   CIRCLE), flash disk DSAVE/DLOAD/DIR/ERASE, and block-graphics commands
   COLOR bg,fg, PLOT x,y,c, LINE x1,y1,x2,y2 and CIRCLE x,y,r on the 64x48
   block grid (see PROGRAMMING.HTML).
4. Use LOAD .GTP to load tape programs. The SOFTWARE folder on this drive
   contains 57 classic Galaksija .gtp programs plus AYTEST.GTP,
   BitmapDemo.gtp, JumpingJack2.gtp, TetrisPlus2.gtp, FlappyBird2.gtp and
   JetpackJoyride.gtp.
   The SOFTWARE 2.0 folder contains the Galaksija 2.0-only programs
   (AYTEST.GTP, BitmapDemo.gtp, FlappyBird2.gtp, JetpackJoyride.gtp,
   JumpingJack2.gtp, TetrisPlus2.gtp).
   Pick one, wait for "Loaded ...", then type RUN and press Enter. AYTEST.GTP
   plays a three-note YM2149 tone, BitmapDemo.gtp shows hi-res 256x208 bitmap
   colour bands/checkerboard/title, JumpingJack2.gtp is Jumping Jack with row
   colours, a yellow-head / red-body / blue-pants player and YM2149 music/SFX,
   TetrisPlus2.gtp is Tetris Plus with solid colour pieces (one fixed
   colour per piece), Korobeiniki (Tetris theme) YM2149 music, and
   move/rotate/drop/lock/line/game-over sound effects, and FlappyBird2.gtp is
   an original Flappy Bird with a colourful block-graphics playfield and
   YM2149 flap/score/crash effects, and JetpackJoyride.gtp is an original
   Jetpack Joyride-style game with a colourful lab block-graphics playfield,
   ceiling/floor electric zappers and YM2149 engine/coin/crash effects (sound requires a click/keypress in the
   page first so WebAudio can start; SPACE or Up acts, SPACE retries,
   BRK exits to BASIC).
   Credits and sources for the classic games and projects are in README.md
   and section 8 of PROGRAMMING.HTML. Special thanks to Voja Antonić, the
   legend behind Galaksija.
5. RESET resets the emulated machine and boots straight to READY. The lower
   status panel shows connection state, loading progress (percentage bar),
   the next step, and clear errors; the TV overlay prompts you to click the
   screen whenever a connection is needed.

Keys:
  Enter = RET, Backspace/Left = left arrow/delete, Esc = BRK,
  Delete = DEL, Insert = REPT, F1 = LIST/STOP,
  Alt+C/S/Z/X = Ć/Š/Ž/Č (or type Serbian characters directly).

Programming manual: open PROGRAMMING.HTML from this drive in a browser.

The web files are also in the project at ~/Code/galaksija-2/web/.
