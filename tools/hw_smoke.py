#!/usr/bin/env python3
"""Hardware smoke test for Galaksija 2.0 over USB CDC (stdlib only)."""
import os, sys, time, select, termios, tty, fcntl, struct, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = sys.argv[1] if len(sys.argv) > 1 else '/dev/ttyACM0'
SYNC0, SYNC1 = 0xA5, 0x5A
CMD_KEY, CMD_RESET, CMD_WRITE_MEM, CMD_WARM_START = 0x01, 0x02, 0x04, 0x05
RSP_VIDEO, RSP_ACK, RSP_AUDIO, RSP_BITMAP = 0x82, 0x83, 0x84, 0x85
BITMAP_SIZE = 6656

def make_frame(typ, payload=b''):
    n = len(payload)
    hdr = bytes((typ, n & 0xFF, (n >> 8) & 0xFF))
    chk = (sum(hdr) + sum(payload)) & 0xFF
    return bytes((SYNC0, SYNC1)) + hdr + payload + bytes((chk,))

class Link:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        tty.setraw(self.fd)
        attrs = termios.tcgetattr(self.fd)
        attrs[4] = attrs[5] = termios.B115200
        termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        try:
            fcntl.ioctl(self.fd, termios.TIOCMBIS,
                        struct.pack('I', termios.TIOCM_DTR | termios.TIOCM_RTS))
        except Exception:
            pass
        self.reset_parser()
        self.screen = bytearray(512)
        self.attrs = bytearray(512)
        self.attrs2 = bytearray(512)
        self.attrs3 = bytearray(512)
        self.bitmap = bytearray(BITMAP_SIZE)
        self.bitmap_frames = 0
        self.flags = 0
        self.video_frames = 0
        self.audio_frames = 0
        self.audio_max = 0
        self.acks = []
        self.bad_frames = 0

    def reset_parser(self):
        self.state = 0
        self.typ = 0
        self.length = 0
        self.pos = 0
        self.buf = bytearray()
        self.sum = 0

    def send(self, typ, payload=b''):
        os.write(self.fd, make_frame(typ, payload))

    def rx_byte(self, b):
        st = self.state
        if st == 0:
            if b == SYNC0: self.state = 1
        elif st == 1:
            self.state = 2 if b == SYNC1 else (1 if b == SYNC0 else 0)
        elif st == 2:
            self.typ = b; self.sum = b; self.state = 3
        elif st == 3:
            self.length = b; self.sum = (self.sum + b) & 0xFF; self.state = 4
        elif st == 4:
            self.length |= b << 8; self.sum = (self.sum + b) & 0xFF
            self.pos = 0
            if self.length > BITMAP_SIZE:
                self.state = 0; return
            self.buf = bytearray()
            self.state = 5 if self.length else 6
        elif st == 5:
            if len(self.buf) < BITMAP_SIZE:
                self.buf.append(b)
            self.sum = (self.sum + b) & 0xFF
            self.pos += 1
            if self.pos >= self.length: self.state = 6
        elif st == 6:
            if b == self.sum:
                self.dispatch()
            else:
                self.bad_frames += 1
            self.state = 0

    def dispatch(self):
        t, p = self.typ, self.buf
        if t == RSP_VIDEO and len(p) == 2049:
            self.screen[:] = p[:512]
            self.attrs[:] = p[512:1024]
            self.attrs2[:] = p[1024:1536]
            self.attrs3[:] = p[1536:2048]
            self.flags = p[2048]
            self.video_frames += 1
        elif t == RSP_BITMAP and len(p) == BITMAP_SIZE:
            self.bitmap[:] = p
            self.bitmap_frames += 1
        elif t == RSP_AUDIO and (len(p) & 1) == 0:
            self.audio_frames += 1
            if len(p):
                samples = struct.unpack('<%dh' % (len(p) // 2), p)
                m = max(abs(s) for s in samples)
                if m > self.audio_max: self.audio_max = m
        elif t == RSP_ACK and len(p) == 1:
            self.acks.append(p[0])

    def pump(self, seconds):
        end = time.monotonic() + seconds
        while True:
            rem = end - time.monotonic()
            if rem <= 0: break
            r, _, _ = select.select([self.fd], [], [], min(rem, 0.05))
            if not r: continue
            try:
                data = os.read(self.fd, 4096)
            except BlockingIOError:
                continue
            for b in data: self.rx_byte(b)

    def wait_ack(self, timeout=2.0):
        deadline = time.monotonic() + timeout
        while not self.acks and time.monotonic() < deadline:
            self.pump(0.02)
        if not self.acks:
            raise TimeoutError('ACK timeout')
        st = self.acks.pop(0)
        # drain any extra stale ACKs
        self.acks.clear()
        if st != 0:
            raise RuntimeError('ACK status %d' % st)

    def to_ascii(self):
        rows = []
        for y in range(16):
            row = self.screen[y * 32:(y + 1) * 32]
            rows.append(''.join(chr(c & 0x7F) if 32 <= (c & 0x7F) < 127 else ' '
                                for c in row))
        return rows

    def has_text(self, needle):
        return any(needle in r for r in self.to_ascii())

    def dump(self):
        for r in self.to_ascii(): print('|%s|' % r)

SHIFT = 53
SYMS = {
    ';': (42, False), ':': (43, False), ',': (44, False), '=': (45, False),
    '.': (46, False), '/': (47, False),
    '!': (33, True), '"': (34, True), '#': (35, True), '$': (36, True),
    '%': (37, True), '&': (38, True), '(': (40, True), ')': (41, True),
    '+': (42, True), '*': (43, True), '<': (44, True), '-': (45, True),
    '>': (46, True), '?': (47, True), '_': (32, True),
}

def key_code(c):
    if 'a' <= c <= 'z': return ord(c) - 96, False
    if 'A' <= c <= 'Z': return ord(c) - 64, False
    if '0' <= c <= '9': return 32 + ord(c) - 48, False
    if c == ' ': return 31, False
    if c == '\n': return 48, False
    return SYMS[c]

def press(link, c):
    code, shift = key_code(c)
    if shift:
        link.send(CMD_KEY, bytes((SHIFT, 1)))
        link.pump(0.008)
    link.send(CMD_KEY, bytes((code, 1)))
    link.pump(0.075)
    link.send(CMD_KEY, bytes((code, 0)))
    if shift:
        link.pump(0.005)
        link.send(CMD_KEY, bytes((SHIFT, 0)))
    link.pump(0.02)

def type_text(link, s):
    for ch in s:
        press(link, ch)

def parse_gtp(path):
    data = open(path, 'rb').read()
    writes = []
    pos = 0
    blocks = 0
    ok = True
    while pos + 5 <= len(data):
        typ = data[pos]
        ln = int.from_bytes(data[pos + 1:pos + 5], 'little')
        if pos + 5 + ln > len(data):
            ok = False; break
        p, end = pos + 5, pos + 5 + ln
        if typ in (0, 1):
            if ln < 7 or data[p] != 0xA5:
                ok = False; break
            start = int.from_bytes(data[p + 1:p + 3], 'little')
            stop = int.from_bytes(data[p + 3:p + 5], 'little')
            size = stop - start
            if stop < start or p + 5 + size + 1 > end:
                ok = False; break
            writes.append((start, data[p + 5:p + 5 + size]))
            blocks += 1
        pos = end
        if pos == len(data): break
    if ok and pos == len(data) and blocks > 0:
        return writes
    if len(data) >= 12 and data[0] == 0 and data[5] == 0xA5:
        start = int.from_bytes(data[6:8], 'little')
        stop = int.from_bytes(data[8:10], 'little')
        if stop > start and 10 + (stop - start) <= len(data):
            return [(start, data[10:10 + (stop - start)])]
    raise ValueError('Unrecognised .GTP format')

def load_gtp(link, path):
    t0 = time.monotonic()
    chunks = 0
    total = 0
    for addr, data_bytes in parse_gtp(path):
        for off in range(0, len(data_bytes), 1024):
            chunk = data_bytes[off:off + 1024]
            a = (addr + off) & 0xFFFF
            payload = bytes((a & 0xFF, a >> 8)) + chunk
            link.send(CMD_WRITE_MEM, payload)
            link.wait_ack()
            chunks += 1
            total += len(chunk)
    link.send(CMD_WARM_START, b'')
    link.wait_ack()
    return time.monotonic() - t0, chunks, total

def ensure_conf_gtps():
    out = os.path.join(os.environ.get('TMPDIR') or '/tmp', 'galaksija2-tests')
    names = ['conf_colour.gtp', 'conf_sound.gtp', 'conf_romc.gtp',
             'conf_gfx.gtp', 'conf_disk.gtp', 'conf_bitmap.gtp']
    if not all(os.path.exists(os.path.join(out, n)) for n in names):
        print('emitting conformance .gtp files via tests/run.sh')
        subprocess.run([os.path.join(ROOT, 'tests/run.sh')], cwd=ROOT, check=True)
    return out

def main():
    print('opening', PORT)
    link = Link(PORT)
    results = []
    def check(ok, name, detail=''):
        results.append(ok)
        print(('ok   ' if ok else 'FAIL ') + name + ((' — ' + detail) if detail else ''))

    # 1. Boot video + frame pacing
    link.pump(0.3)
    check(link.video_frames > 0, 'boot: video frame received',
          'frames=%d bad=%d' % (link.video_frames, link.bad_frames))
    check(link.has_text('READY'), 'boot: screen shows READY')
    if not link.has_text('READY'): link.dump()

    a0, t0 = link.audio_frames, time.monotonic()
    link.audio_max = 0
    link.pump(2.0)
    dt = time.monotonic() - t0
    rate = (link.audio_frames - a0) / dt
    check(45 <= rate <= 55, 'pacing: audio ~50 frames/s', '%.1f/s' % rate)
    check(link.audio_max == 0, 'audio: silent after reset', 'peak=%d' % link.audio_max)

    # 2. BASIC typing
    type_text(link, 'PRINT 6*7\n')
    link.pump(0.5)
    check(link.has_text('42'), 'basic: PRINT 6*7 shows 42')
    if not link.has_text('42'): link.dump()

    # 3. Load FlappyBird2 (7 chunks)
    load_s, chunks, total = load_gtp(
        link, os.path.join(ROOT, 'assets/software/FlappyBird2.gtp'))
    check(total > 0, 'loader: GTP written over 1024-byte chunks',
          '%d bytes, %d chunks, %.0f ms' % (total, chunks, load_s * 1000))
    link.pump(0.1)
    type_text(link, 'RUN\n')
    link.pump(0.8)
    check(link.has_text('FLAPPY BIRD'), 'flappy: title screen')
    if not link.has_text('FLAPPY BIRD'): link.dump()

    # 4. Start game, verify colour/SFX
    press(link, ' ')
    link.pump(0.2)
    check(not link.has_text('FLAPPY BIRD') and (link.flags & 3) == 3,
          'flappy: game started, colour+3-band flags', 'flags=0x%02x' % link.flags)
    link.audio_max = 0
    press(link, ' ')                 # flap while playing -> SFX
    link.pump(0.15)
    check(link.audio_max > 500, 'flappy: SFX audible on audio stream',
          'peak=%d' % link.audio_max)

    # 5. Crash -> GAME OVER
    link.pump(2.0)
    check(link.has_text('GAME OVER'), 'flappy: GAME OVER after crash')
    if not link.has_text('GAME OVER'): link.dump()

    press(link, ' ')
    link.pump(0.3)
    check(not link.has_text('GAME OVER') and link.has_text('0'),
          'flappy: Space retries and HUD returns')

    # 6. BRK exit back to BASIC
    code = 49  # Escape / BRK
    link.send(CMD_KEY, bytes((code, 1)))
    link.pump(0.075)
    link.send(CMD_KEY, bytes((code, 0)))
    link.pump(0.5)
    check(link.has_text('READY') and link.flags == 0x01 and link.attrs[0] == 0x0F,
          'flappy: BRK exits to READY, attrs/mode restored',
          'flags=0x%02x attr0=0x%02x' % (link.flags, link.attrs[0]))

    # 7. ROM/Z80 conformance programs on real hardware
    conf = ensure_conf_gtps()

    def run_conf(fname, usr):
        link.send(CMD_RESET, b'')
        link.pump(0.5)
        load_gtp(link, os.path.join(conf, fname))
        link.pump(0.15)
        type_text(link, 'A=USR(%d)\n' % usr)
        link.pump(0.35)

    run_conf('conf_colour.gtp', 12288)
    check(link.flags == 7 and link.attrs[0] == 0x2F and
          link.attrs2[0] == 0x9A and link.attrs3[0] == 0x0E,
          'conf colour: port 0x80 + 3 attribute planes',
          'flags=%02x a0=%02x/%02x/%02x' %
          (link.flags, link.attrs[0], link.attrs2[0], link.attrs3[0]))

    link.send(CMD_RESET, b'')
    link.pump(0.5)
    load_gtp(link, os.path.join(conf, 'conf_sound.gtp'))
    link.pump(0.15)
    link.audio_max = 0
    type_text(link, 'A=USR(12544)\n')
    link.pump(0.35)
    check(link.audio_max > 500, 'conf sound: YM2149 tone A produces PCM',
          'peak=%d' % link.audio_max)

    for fname, usr, label in (
        ('conf_romc.gtp', 12800, 'romc overlay'),
        ('conf_gfx.gtp', 13056, 'romc graphics'),
        ('conf_disk.gtp', 13312, 'flash disk'),
    ):
        run_conf(fname, usr)
        check(link.flags == 7, 'conf %s: pass (port 0x80=7)' % label,
              'flags=%02x' % link.flags)
        if link.flags != 7:
            link.dump()

    run_conf('conf_bitmap.gtp', 13568)
    check(link.flags == 0x09 and link.bitmap[0] == 0xAA and
          link.bitmap[BITMAP_SIZE - 1] == 0x55 and link.attrs[0] == 0x2F,
          'conf hi-res bitmap: RAM/flags/RSP_BITMAP',
          'flags=%02x b0=%02x b-%d=%02x frames=%d' %
          (link.flags, link.bitmap[0], BITMAP_SIZE - 1,
           link.bitmap[BITMAP_SIZE - 1], link.bitmap_frames))

    # BitmapDemo.gtp: real program using hi-res bitmap + BRK exit
    link.send(CMD_RESET, b'')
    link.pump(0.5)
    load_gtp(link, os.path.join(ROOT, 'assets', 'software', 'BitmapDemo.gtp'))
    link.pump(0.15)
    type_text(link, 'RUN\n')
    link.pump(0.5)
    check(link.flags == 0x09 and link.bitmap[0] == 0xAA and
          link.bitmap[BITMAP_SIZE - 1] == 0x55,
          'bitmap demo: runs, colour bitmap checkerboard',
          'flags=%02x b0=%02x' % (link.flags, link.bitmap[0]))
    link.send(CMD_KEY, bytes((49, 1)))
    link.pump(0.075)
    link.send(CMD_KEY, bytes((49, 0)))
    link.pump(0.4)
    check(link.flags == 1 and link.attrs[0] == 0x0F,
          'bitmap demo: BRK restores text mode/attrs',
          'flags=%02x a0=%02x' % (link.flags, link.attrs[0]))

    link.send(CMD_RESET, b'')
    link.pump(0.5)
    check(link.has_text('READY'), 'reset returns to READY after conformance')

    # 8. BASIC 2.0 command regression on real hardware
    def reset_basic():
        link.send(CMD_RESET, b'')
        link.pump(0.6)

    reset_basic()
    link.audio_max = 0
    type_text(link, 'SOUND 0,180\nSOUND 1,1\nSOUND 8,15\nSOUND 7,62\n')
    link.pump(0.2)
    check(link.audio_max > 500 and not link.has_text('WHAT?'),
          'basic SOUND: writes AY registers and produces tone',
          'peak=%d' % link.audio_max)

    reset_basic()
    type_text(link, 'PLAY 1,60,25')
    link.audio_max = 0
    press(link, '\n')
    link.pump(0.15)
    check(link.audio_max > 500 and not link.has_text('WHAT?'),
          'basic PLAY: tone plays during duration', 'peak=%d' % link.audio_max)
    link.pump(0.7)
    link.audio_max = 0
    link.pump(0.2)
    check(link.audio_max == 0, 'basic PLAY: mutes after duration',
          'peak=%d' % link.audio_max)

    reset_basic()
    type_text(link, 'COLOR 2,14\n')
    link.pump(0.2)
    check(link.flags == 1 and link.attrs[0] == 0x2E and
          link.attrs2[0] == 0xEE and link.attrs3[0] == 0x0E and
          not link.has_text('WHAT?'),
          'basic COLOR: fills attribute planes',
          'flags=%02x a0=%02x/%02x/%02x' %
          (link.flags, link.attrs[0], link.attrs2[0], link.attrs3[0]))
    type_text(link, 'COLOR 0,15\nPLOT 1,1,1\n')
    link.pump(0.2)
    check(link.screen[0] == 0x88 and not link.has_text('WHAT?'),
          'basic PLOT: sets block pixel', 'screen0=%02x' % link.screen[0])
    type_text(link, 'PLOT 1,1,0\n')
    link.pump(0.2)
    check(link.screen[0] == 0x80 and not link.has_text('WHAT?'),
          'basic PLOT: clears block pixel', 'screen0=%02x' % link.screen[0])
    type_text(link, 'LINE 0,45,7,45\n')
    link.pump(0.2)
    check(all(link.screen[15 * 32 + i] == 0x83 for i in range(4)) and
          not link.has_text('WHAT?'), 'basic LINE: draws horizontal blocks')
    type_text(link, 'CIRCLE 50,40,5\n')
    link.pump(0.2)
    check(link.screen[11 * 32 + 25] == 0xB0 and
          link.screen[15 * 32 + 25] == 0x83 and
          link.screen[13 * 32 + 22] == 0xAA and
          link.screen[13 * 32 + 27] == 0xAA and not link.has_text('WHAT?'),
          'basic CIRCLE: draws block ring')
    type_text(link, 'COLOR 20,0\n')
    link.pump(0.2)
    check(link.has_text('WHAT?'), 'basic COLOR: rejects out-of-range colour')

    reset_basic()
    type_text(link, 'HIRES 1\n')
    link.pump(0.2)
    check(link.flags == 0x09 and not link.has_text('WHAT?'),
          'basic HIRES 1: colour bitmap mode', 'flags=%02x' % link.flags)
    type_text(link, 'PIXEL 0,0,1\nPIXEL 255,207,1\n')
    link.pump(0.4)
    check(not link.has_text('WHAT?') and link.bitmap[0] == 0x80 and
          link.bitmap[BITMAP_SIZE - 1] == 0x01,
          'basic PIXEL: sets bitmap RAM bits',
          'b0=%02x last=%02x' % (link.bitmap[0], link.bitmap[-1]))
    type_text(link, 'LINE 0,10,15,10\n')
    link.pump(0.4)
    check(not link.has_text('WHAT?') and link.bitmap[10 * 32] == 0xFF and
          link.bitmap[10 * 32 + 1] == 0xFF,
          'basic LINE in bitmap mode: draws hi-res line')
    type_text(link, 'CIRCLE 50,50,10\n')
    link.pump(0.4)
    check(not link.has_text('WHAT?') and
          (link.bitmap[50 * 32 + 7] & 0x08) != 0,
          'basic CIRCLE in bitmap mode: draws hi-res circle')
    type_text(link, 'COLOR 2,14\n')
    link.pump(0.4)
    check(link.flags == 0x09 and link.attrs[0] == 0x2E and
          not link.has_text('WHAT?'),
          'basic COLOR: preserves bitmap mode',
          'flags=%02x a0=%02x' % (link.flags, link.attrs[0]))
    type_text(link, 'HIRES 0\n')
    link.pump(0.3)
    check(link.flags == 1 and not link.has_text('WHAT?'),
          'basic HIRES 0: returns to text mode', 'flags=%02x' % link.flags)

    reset_basic()
    type_text(link, '10 PRINT 42\n')
    type_text(link, 'DSAVE "TEST"\n')
    link.pump(1.0)                 # includes flash commit of dirty blocks
    check(not link.has_text('WHAT?'), 'basic DSAVE: saves program')
    reset_basic()
    type_text(link, 'DLOAD "TEST"\n')
    link.pump(0.3)
    check(not link.has_text('WHAT?'), 'basic DLOAD: loads saved file')
    type_text(link, 'RUN\n')
    link.pump(0.3)
    check(link.has_text('42') and not link.has_text('WHAT?'),
          'basic DLOAD: loaded program runs')
    type_text(link, 'DIR\n')
    link.pump(0.3)
    check(link.has_text('TEST') and not link.has_text('WHAT?'),
          'basic DIR: lists saved file')
    type_text(link, 'ERASE "TEST"\n')
    link.pump(0.5)
    check(not link.has_text('WHAT?'), 'basic ERASE: deletes file')
    type_text(link, 'DLOAD "TEST"\n')
    link.pump(0.3)
    check(link.has_text('WHAT?'), 'basic DLOAD: missing file prints WHAT?')

    print('RESULT:', 'PASS' if all(results) else 'FAIL',
          '(%d checks, bad_frames=%d)' % (len(results), link.bad_frames))
    os.close(link.fd)
    return 0 if all(results) else 1

if __name__ == '__main__':
    sys.exit(main())
