'use strict';

const SYNC0 = 0xA5, SYNC1 = 0x5A;
const CMD_KEY = 0x01, CMD_RESET = 0x02;
const CMD_WRITE_MEM = 0x04, CMD_WARM_START = 0x05;
const RSP_SCREEN = 0x81, RSP_VIDEO = 0x82, RSP_ACK = 0x83, RSP_AUDIO = 0x84;
const RSP_BITMAP = 0x85;
const BITMAP_SIZE = 6656;
const SCREEN_W = 256, SCREEN_H = 208;
const GW = 8, GH = 13, COLS = 32, ROWS = 16;

const canvas = document.getElementById('screen');
const ctx = canvas.getContext('2d');
const img = ctx.createImageData(SCREEN_W, SCREEN_H);
const img32 = new Uint32Array(img.data.buffer);
const tvEl = document.querySelector('.tv');
const resetBtn = document.getElementById('reset');
const loadBtn = document.getElementById('load');
const manualBtn = document.getElementById('manual');
const fileEl = document.getElementById('file');
const statusEl = document.getElementById('status');
const hintEl = document.getElementById('hint');
const progressEl = document.getElementById('progress');
const progressBar = document.getElementById('progress-bar');
const screenHintEl = document.getElementById('screen-hint');
const loadBtnLabel = loadBtn ? loadBtn.textContent : 'Učitaj .GTP';

let font = null;
const screen = new Uint8Array(512);
const attrs = new Uint8Array(512);
const attrs2 = new Uint8Array(512);
const attrs3 = new Uint8Array(512);
const bitmap = new Uint8Array(BITMAP_SIZE);
let colorMode = false;
let colorExt = false;
let colorHalf = false;
let hiRes = false;
let dirty = true;
let port = null, reader = null, writer = null;
let connected = false;
let videoStarted = false;
let loading = false;
let resetPending = false;
let writeChain = Promise.resolve();
let noiseSeed = 0x19860562;
let lastNoiseTime = 0;
const activeKeys = new Map();

// --- YM2149 audio playback (signed 16-bit LE mono, 22050 Hz over RSP_AUDIO) ---
const AUDIO_INV_SCALE = 1 / 32768;
const AUDIO_WORKLET_CODE = `
class GalAudioProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ring = new Float32Array(32768);
    this.mask = 32767;
    this.rd = 0;
    this.wr = 0;
    this.frac = 0;
    this.step = 22050 / sampleRate;
    this.port.onmessage = (e) => {
      const d = e.data;
      if (!d) {
        this.rd = 0; this.wr = 0; this.frac = 0;
        return;
      }
      const n = d.length;
      let avail = this.wr - this.rd;
      if (avail + n > this.ring.length) {
        this.rd += Math.min(avail + n - this.ring.length, avail);
        this.frac = 0;
      }
      let wr = this.wr;
      for (let i = 0; i < n; i++) {
        this.ring[wr & this.mask] = d[i];
        wr++;
      }
      this.wr = wr;
      // Bound latency to ~0.4 s; drop down to ~0.12 s if we fall behind.
      if (wr - this.rd > 22050 * 0.4) {
        this.rd = Math.floor(wr - 22050 * 0.12);
        this.frac = 0;
      }
    };
  }
  process(inputs, outputs) {
    const out = outputs[0][0];
    if (!out) return true;
    const ring = this.ring, mask = this.mask, step = this.step;
    let rd = this.rd, wr = this.wr, frac = this.frac;
    for (let i = 0; i < out.length; i++) {
      if (rd < wr) {
        const a = ring[rd & mask];
        const b = (rd + 1 < wr) ? ring[(rd + 1) & mask] : a;
        out[i] = a + (b - a) * frac;
        frac += step;
        while (frac >= 1) {
          frac -= 1;
          rd++;
          if (rd >= wr) { rd = wr; frac = 0; break; }
        }
      } else {
        out[i] = 0;
        frac = 0;
      }
    }
    this.rd = rd; this.wr = wr; this.frac = frac;
    return true;
  }
}
registerProcessor('gal-audio', GalAudioProcessor);
`;
let audioCtx = null, audioProc = null, audioFilter = null, audioGain = null;
let audioInitPromise = null;

function audioClear() {
  if (audioProc) audioProc.port.postMessage(null);
}

function audioPush(buf, n) {
  if (!audioProc || !audioCtx || audioCtx.state !== 'running' || n <= 0) return;
  const out = new Float32Array(n);
  if ((buf.byteOffset & 1) === 0) {
    const samples = new Int16Array(buf.buffer, buf.byteOffset, n);
    for (let i = 0; i < n; i++) out[i] = samples[i] * AUDIO_INV_SCALE;
  } else {
    for (let i = 0; i < n; i++) {
      const v = ((buf[2 * i] | (buf[2 * i + 1] << 8)) << 16) >> 16;
      out[i] = v * AUDIO_INV_SCALE;
    }
  }
  audioProc.port.postMessage(out, [out.buffer]);
}

function initAudio() {
  if (audioInitPromise) return audioInitPromise;
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) {
    audioInitPromise = Promise.resolve();
    return audioInitPromise;
  }
  audioCtx = new AC();
  if (!audioCtx.audioWorklet) {
    console.error('AudioWorklet nije podržan');
    audioInitPromise = Promise.resolve();
    return audioInitPromise;
  }
  // data: URL (not blob:) works for AudioWorklet modules from file://,
  // where the page has an opaque origin and blob: module loads are blocked.
  const url = 'data:application/javascript,' +
    encodeURIComponent(AUDIO_WORKLET_CODE);
  audioInitPromise = audioCtx.audioWorklet.addModule(url).then(() => {
    audioProc = new AudioWorkletNode(audioCtx, 'gal-audio', {
      numberOfInputs: 0, numberOfOutputs: 1, outputChannelCount: [1],
    });
    audioFilter = audioCtx.createBiquadFilter();
    audioFilter.type = 'highpass';
    audioFilter.frequency.value = 30;   // remove PSG DC offset
    audioFilter.Q.value = 0.7;
    audioGain = audioCtx.createGain();
    audioGain.gain.value = 0.5;
    audioProc.connect(audioFilter);
    audioFilter.connect(audioGain);
    audioGain.connect(audioCtx.destination);
  }).catch(err => {
    console.error('Inicijalizacija AudioWorklet-a nije uspela:', err);
  });
  return audioInitPromise;
}

function unlockAudio() {
  initAudio();
  if (audioCtx && audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});
}

window.addEventListener('pointerdown', unlockAudio, { capture: true, passive: true });
window.addEventListener('keydown', unlockAudio, { capture: true });

// Galaksija 2.0 "Jadran 16" palette: 0-7 normal (background/dim),
// 8-15 bright (foreground). Warm off-white default, tuned for a CRT look.
const PALETTE = [
  0x0A, 0x0D, 0x12,  0x1F, 0x4E, 0x9E,  0xA8, 0x32, 0x32,  0x7D, 0x3C, 0x98,
  0x2F, 0x7D, 0x4F,  0x1B, 0x7F, 0x8C,  0xB8, 0x86, 0x1B,  0xB8, 0xB0, 0xA0,
  0x4A, 0x53, 0x62,  0x5B, 0x8C, 0xFF,  0xFF, 0x6B, 0x63,  0xD5, 0x8A, 0xFF,
  0x5F, 0xD9, 0x8A,  0x4F, 0xD8, 0xE5,  0xFF, 0xD1, 0x66,  0xFF, 0xF4, 0xDC,
];
const PALETTE32 = new Uint32Array(16);
for (let i = 0; i < 16; i++) {
  const o = i * 3;
  PALETTE32[i] = (0xFF000000 | (PALETTE[o + 2] << 16) | (PALETTE[o + 1] << 8) | PALETTE[o]) >>> 0;
}
const MONO_FG32 = (0xFF000000 | (0x6D << 16) | (0xC4 << 8) | 0xF2) >>> 0;
const MONO_BG32 = (0xFF000000 | (0x0A << 16) | (0x0C << 8) | 0x0E) >>> 0;

function setStatus(msg, kind) {
  if (!statusEl) return;
  statusEl.textContent = msg || '';
  statusEl.className = 'status' + (kind ? ' ' + kind : '');
}

function setHint(msg) {
  if (hintEl) hintEl.textContent = msg || '';
}

function setProgress(frac) {
  if (!progressEl || !progressBar) return;
  if (frac == null) {
    progressEl.hidden = true;
    progressBar.style.width = '0%';
    progressEl.setAttribute('aria-valuenow', '0');
    return;
  }
  const pct = Math.max(0, Math.min(100, Math.round(frac * 100)));
  progressEl.hidden = false;
  progressBar.style.width = pct + '%';
  progressEl.setAttribute('aria-valuenow', String(pct));
}

function setScreenHint(msg) {
  if (screenHintEl) screenHintEl.textContent = msg || '';
}

function setBusy(on) {
  loading = on;
  const disabled = !connected || on;
  if (resetBtn) resetBtn.disabled = disabled;
  if (loadBtn) {
    loadBtn.disabled = disabled;
    loadBtn.textContent = on ? 'Učitavam…' : loadBtnLabel;
  }
}

function formatBytes(n) {
  return n < 1024 ? `${n} B` : `${(n / 1024).toFixed(1)} KB`;
}

function screenContains(needle) {
  for (let y = 0; y < ROWS; y++) {
    let row = '';
    for (let x = 0; x < COLS; x++) {
      const c = screen[y * COLS + x] & 0x7F;
      row += (c >= 32 && c < 127) ? String.fromCharCode(c) : ' ';
    }
    if (row.includes(needle)) return true;
  }
  return false;
}

function showConnectedHint() {
  setStatus('Povezano — slika uživo', 'ok');
  setHint('Pritisni Učitaj .GTP da izabereš program ili kucaj BASIC komande na TV-u.');
}

function checkResetDone() {
  if (!resetPending || !screenContains('READY')) return;
  resetPending = false;
  setStatus("Mašina resetovana — @'READY prompt je spreman.", 'ok');
  setHint('Ukucaj BASIC komandu ili učitaj program pomoću Učitaj .GTP.');
}

function base64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function loadFont() {
  if (typeof window.GAL_FONT_B64 === 'string' && window.GAL_FONT_B64.length) {
    font = base64ToBytes(window.GAL_FONT_B64);
    dirty = true;
    return Promise.resolve();
  }
  return fetch('font8.bin').then(r => r.arrayBuffer()).then(buf => {
    font = new Uint8Array(buf);
    dirty = true;
  }).catch(err => {
    console.error('Ne mogu da učitam font8.bin:', err);
    setStatus('Ne mogu da učitam font8.bin: ' + err.message, 'err');
  });
}

function glyphIndex(c) {
  if (c >= 64) {
    if (c < 96) c -= 64;
    else if (c >= 128) c = (c < 192) ? (c - 128 + 64) : (c - 192 + 64);
  }
  return c & 0x7F;
}

const GLYPH_LUT = new Uint8Array(256);
for (let i = 0; i < 256; i++) GLYPH_LUT[i] = glyphIndex(i);

function renderBitmap() {
  const out = img32;
  const cm = colorMode;
  for (let y = 0; y < SCREEN_H; y++) {
    const cellRow = ((y / GH) | 0) * COLS;
    const rowByte = y * 32;
    let p = y * SCREEN_W;
    for (let col = 0; col < COLS; col++) {
      const bits = bitmap[rowByte + col];
      let fg = MONO_FG32, bg = MONO_BG32;
      if (cm) {
        const attr = attrs[cellRow + col];
        fg = PALETTE32[attr & 0x0F];
        bg = PALETTE32[(attr >> 4) & 0x0F];
      }
      out[p] = (bits & 0x80) ? fg : bg;
      out[p + 1] = (bits & 0x40) ? fg : bg;
      out[p + 2] = (bits & 0x20) ? fg : bg;
      out[p + 3] = (bits & 0x10) ? fg : bg;
      out[p + 4] = (bits & 0x08) ? fg : bg;
      out[p + 5] = (bits & 0x04) ? fg : bg;
      out[p + 6] = (bits & 0x02) ? fg : bg;
      out[p + 7] = (bits & 0x01) ? fg : bg;
      p += 8;
    }
  }
}

function render() {
  if (hiRes) {
    renderBitmap();
    ctx.putImageData(img, 0, 0);
    return;
  }
  if (!font) return;
  const cm = colorMode;
  const ce = cm && colorExt;
  const chf = cm && colorHalf;
  const out = img32;
  for (let row = 0; row < ROWS; row++) {
    const rowCell = row * COLS;
    let p = row * GH * SCREEN_W;
    for (let col = 0; col < COLS; col++) {
      const cell = rowCell + col;
      const base = GLYPH_LUT[screen[cell]] * GH;
      let fg = MONO_FG32;
      let fgMid = MONO_FG32;
      let fgBot = MONO_FG32;
      let fr = 0;
      let bg = MONO_BG32;
      if (cm) {
        const attr = attrs[cell];
        fg = PALETTE32[attr & 0x0F];
        bg = PALETTE32[(attr >> 4) & 0x0F];
        if (ce) {
          const a2 = attrs2[cell];
          fgMid = PALETTE32[a2 & 0x0F];
          fgBot = PALETTE32[(a2 >> 4) & 0x0F];
        }
        if (chf) fr = PALETTE32[attrs3[cell] & 0x0F];
      }
      let q = p;
      for (let gy = 0; gy < GH; gy++) {
        const bits = font[base + gy];
        // 3-band foreground: glyph pixel rows 0-3 top, 4-8 middle, 9-12 bottom.
        const fgc = ce ? (gy <= 3 ? fg : (gy <= 8 ? fgMid : fgBot)) : fg;
        if (chf) {
          out[q] = (bits & 0x80) ? fgc : bg;
          out[q + 1] = (bits & 0x40) ? fgc : bg;
          out[q + 2] = (bits & 0x20) ? fgc : bg;
          out[q + 3] = (bits & 0x10) ? fgc : bg;
          out[q + 4] = (bits & 0x08) ? fr : bg;
          out[q + 5] = (bits & 0x04) ? fr : bg;
          out[q + 6] = (bits & 0x02) ? fr : bg;
          out[q + 7] = (bits & 0x01) ? fr : bg;
        } else {
          out[q] = (bits & 0x80) ? fgc : bg;
          out[q + 1] = (bits & 0x40) ? fgc : bg;
          out[q + 2] = (bits & 0x20) ? fgc : bg;
          out[q + 3] = (bits & 0x10) ? fgc : bg;
          out[q + 4] = (bits & 0x08) ? fgc : bg;
          out[q + 5] = (bits & 0x04) ? fgc : bg;
          out[q + 6] = (bits & 0x02) ? fgc : bg;
          out[q + 7] = (bits & 0x01) ? fgc : bg;
        }
        q += SCREEN_W;
      }
      p += GW;
    }
  }
  ctx.putImageData(img, 0, 0);
}

// Pre-rendered snow tile (normal + rolling-bar-brightened), scrolled with
// native row copies instead of regenerating 53k pixels every update.
let snowRows = null, snowBrightRows = null, snowScroll = 0;
function initSnow() {
  const normal = new Uint32Array(SCREEN_W * SCREEN_H);
  const bright = new Uint32Array(SCREEN_W * SCREEN_H);
  let s = noiseSeed;
  for (let i = 0; i < normal.length; i++) {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    const raw = (((s >>> 24) * 3) >> 2) + ((s & 31) - 16);   // slightly dim grey snow
    let v = raw < 0 ? 0 : (raw > 255 ? 255 : raw);
    const b = v < 250 ? v + 5 : 255;    // faint cool CRT tint
    normal[i] = (0xFF000000 | (b << 16) | (v << 8) | v) >>> 0;
    let vb = raw + 42;
    if (vb < 0) vb = 0; else if (vb > 255) vb = 255;
    const bb = vb < 250 ? vb + 5 : 255;
    bright[i] = (0xFF000000 | (bb << 16) | (vb << 8) | vb) >>> 0;
  }
  noiseSeed = s || 0x19860562;
  snowRows = new Array(SCREEN_H);
  snowBrightRows = new Array(SCREEN_H);
  for (let y = 0; y < SCREEN_H; y++) {
    const o = y * SCREEN_W;
    snowRows[y] = normal.subarray(o, o + SCREEN_W);
    snowBrightRows[y] = bright.subarray(o, o + SCREEN_W);
  }
}

function renderStatic(now) {
  if (now - lastNoiseTime < 33) return;   // ~30 fps analog snow
  lastNoiseTime = now;
  if (!snowRows) initSnow();
  const roll = (Math.floor(now / 45) % (SCREEN_H + 24)) - 12;
  snowScroll = (snowScroll + 37 + (Math.floor(now / 33) & 7) * 13) % SCREEN_H;
  for (let y = 0; y < SCREEN_H; y++) {
    const src = (y + snowScroll) % SCREEN_H;
    const row = (y > roll - 7 && y < roll + 7) ? snowBrightRows[src] : snowRows[src];
    img32.set(row, y * SCREEN_W);
  }
  ctx.putImageData(img, 0, 0);
}

function frameLoop(now) {
  if (videoStarted && connected) {
    if (dirty) { dirty = false; render(); }
  } else {
    renderStatic(now || performance.now());
  }
  requestAnimationFrame(frameLoop);
}

function makeFrame(type, payload) {
  const len = payload ? payload.length : 0;
  const out = new Uint8Array(6 + len);
  out[0] = SYNC0; out[1] = SYNC1; out[2] = type;
  out[3] = len & 0xFF; out[4] = (len >> 8) & 0xFF;
  if (len) out.set(payload, 5);
  let sum = 0;
  for (let i = 2; i < 5 + len; i++) sum = (sum + out[i]) & 0xFF;
  out[5 + len] = sum;
  return out;
}

function sendFrame(type, payload) {
  if (!writer) return;
  const bytes = makeFrame(type, payload);
  writeChain = writeChain.then(() => writer.write(bytes)).catch(err => {
    console.error('USB upis nije uspeo:', err);
    setStatus('USB upis nije uspeo: ' + err.message, 'err');
    setHint('Proveri USB kabl, pa klikni TV da se ponovo povežeš.');
  });
}

function sendKey(code, down) {
  sendFrame(CMD_KEY, new Uint8Array([code, down ? 1 : 0]));
}

let ackResolve = null;
function waitAck(timeoutMs = 1500) {
  return new Promise((resolve, reject) => {
    const finish = (ok) => {
      clearTimeout(timer);
      if (ackResolve === onAck) ackResolve = null;
      ok ? resolve() : reject(new Error('nema odgovora od RP2040'));
    };
    const onAck = () => finish(true);
    const timer = setTimeout(() => finish(false), timeoutMs);
    ackResolve = onAck;
  });
}

function sendFrameAck(type, payload) {
  const p = waitAck();
  sendFrame(type, payload);
  return p;
}

const SPECIAL_KEY = {
  Enter: 48, Escape: 49, Delete: 51, Insert: 50,
  F1: 52, Pause: 52,
  ArrowUp: 27, ArrowDown: 28, ArrowLeft: 29, ArrowRight: 30,
  Backspace: 29, ' ': 31,
};
const SERBIAN_KEY = { 'č': 24, 'ć': 3, 'ž': 26, 'š': 19 };
const SYMBOL_KEY = {
  ';': [42, 0], ':': [43, 0], ',': [44, 0], '=': [45, 0], '.': [46, 0], '/': [47, 0],
  '!': [33, 1], '"': [34, 1], '#': [35, 1], '$': [36, 1], '%': [37, 1], '&': [38, 1],
  '(': [40, 1], ')': [41, 1], '+': [42, 1], '*': [43, 1], '<': [44, 1], '-': [45, 1],
  '>': [46, 1], '?': [47, 1], '_': [32, 1],
};

function mapKeyEvent(e) {
  const k = e.key;

  if (e.altKey) {
    switch (e.code) {
      case 'KeyC': return { gal: 3, shift: true };   // Ć
      case 'KeyS': return { gal: 19, shift: true };  // Š
      case 'KeyZ': return { gal: 26, shift: true };  // Ž
      case 'KeyX': return { gal: 24, shift: true };  // Č
    }
  }

  if (Object.prototype.hasOwnProperty.call(SPECIAL_KEY, k)) return { gal: SPECIAL_KEY[k] };

  const lk = k.length === 1 ? k.toLowerCase() : k;
  if (Object.prototype.hasOwnProperty.call(SERBIAN_KEY, lk)) {
    return { gal: SERBIAN_KEY[lk], shift: true };
  }

  if (k.length === 1) {
    const cc = k.charCodeAt(0);
    if (cc >= 65 && cc <= 90) return { gal: cc - 64 };
    if (cc >= 97 && cc <= 122) return { gal: cc - 96 };
    if (cc >= 48 && cc <= 57) return { gal: 32 + (cc - 48) };
  }

  if (Object.prototype.hasOwnProperty.call(SYMBOL_KEY, k)) {
    const sym = SYMBOL_KEY[k];
    return { gal: sym[0], shift: !!sym[1] };
  }
  return null;
}

function onKeyDown(e) {
  if (!connected) return;
  if (e.repeat) { if (activeKeys.has(e.code)) e.preventDefault(); return; }
  const m = mapKeyEvent(e);
  if (!m) return;
  e.preventDefault();
  if (activeKeys.has(e.code)) return;
  activeKeys.set(e.code, m);
  if (m.shift) sendKey(53, true);
  sendKey(m.gal, true);
}

function onKeyUp(e) {
  const m = activeKeys.get(e.code);
  if (!m) return;
  e.preventDefault();
  activeKeys.delete(e.code);
  sendKey(m.gal, false);
  if (m.shift) sendKey(53, false);
}

function releaseAll() {
  for (const m of activeKeys.values()) {
    sendKey(m.gal, false);
    if (m.shift) sendKey(53, false);
  }
  activeKeys.clear();
}

window.addEventListener('keydown', onKeyDown);
window.addEventListener('keyup', onKeyUp);
window.addEventListener('blur', releaseAll);

async function readLoop() {
  rxState = 0;
  while (port && port.readable) {
    reader = port.readable.getReader();
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        if (value) rxChunk(value);
      }
    } catch (err) {
      if (connected) {
        console.error('USB greška pri čitanju:', err);
        setStatus('USB čitanje nije uspelo: ' + err.message, 'err');
      }
    } finally {
      try { reader.releaseLock(); } catch (_) {}
      reader = null;
    }
    if (!port || !connected) break;
  }
}

let rxState = 0, rxType = 0, rxLen = 0, rxPos = 0, rxSum = 0;
const rxBuf = new Uint8Array(BITMAP_SIZE);
const rxScreen = rxBuf.subarray(0, 512);
const rxAttrs = rxBuf.subarray(512, 1024);
const rxAttrs2 = rxBuf.subarray(1024, 1536);
const rxAttrs3 = rxBuf.subarray(1536, 2048);

function rxChunk(value) {
  let i = 0;
  const n = value.length;
  while (i < n) {
    if (rxState === 5) {
      const rem = rxLen - rxPos;
      const take = (n - i) < rem ? (n - i) : rem;
      const end = i + take;
      rxBuf.set(value.subarray(i, end), rxPos);
      let s = rxSum;
      for (let j = i; j < end; j++) s += value[j];
      rxSum = s & 0xFF;
      rxPos += take;
      i = end;
      if (rxPos >= rxLen) rxState = 6;
    } else {
      rxByte(value[i++]);
    }
  }
}

function rxByte(b) {
  switch (rxState) {
    case 0: if (b === SYNC0) rxState = 1; break;
    case 1: rxState = (b === SYNC1) ? 2 : (b === SYNC0 ? 1 : 0); break;
    case 2: rxType = b; rxSum = b; rxState = 3; break;
    case 3: rxLen = b; rxSum = (rxSum + b) & 0xFF; rxState = 4; break;
    case 4:
      rxLen |= b << 8; rxSum = (rxSum + b) & 0xFF;
      rxPos = 0;
      if (rxLen > rxBuf.length) { rxState = 0; break; }
      rxState = rxLen ? 5 : 6;
      break;
    case 5:
      rxBuf[rxPos++] = b;
      rxSum = (rxSum + b) & 0xFF;
      if (rxPos >= rxLen) rxState = 6;
      break;
    case 6:
      if (b === rxSum && rxType === RSP_VIDEO && rxLen === 2049) {
        screen.set(rxScreen);
        attrs.set(rxAttrs);
        attrs2.set(rxAttrs2);
        attrs3.set(rxAttrs3);
        const flags = rxBuf[2048];
        colorMode = (flags & 1) !== 0;
        colorExt = (flags & 2) !== 0;
        colorHalf = (flags & 4) !== 0;
        hiRes = (flags & 8) !== 0;
        if (!videoStarted) { videoStarted = true; resetPending = false; showConnectedHint(); }
        else checkResetDone();
        dirty = true;
      } else if (b === rxSum && rxType === RSP_SCREEN && rxLen === 512) {
        screen.set(rxScreen);
        colorMode = false;
        colorExt = false;
        colorHalf = false;
        hiRes = false;
        if (!videoStarted) { videoStarted = true; resetPending = false; showConnectedHint(); }
        else checkResetDone();
        dirty = true;
      } else if (b === rxSum && rxType === RSP_BITMAP && rxLen === BITMAP_SIZE) {
        bitmap.set(rxBuf);
        dirty = true;
      } else if (b === rxSum && rxType === RSP_ACK && rxLen === 1) {
        if (ackResolve) { const fn = ackResolve; ackResolve = null; fn(); }
      } else if (b === rxSum && rxType === RSP_AUDIO && (rxLen & 1) === 0 &&
                 rxLen <= rxBuf.length) {
        audioPush(rxBuf, rxLen >> 1);
      }
      rxState = 0;
      break;
  }
}

const GAL_VID = 0x2E8A, GAL_PID = 0x000A;
let connecting = false;
let requesting = false;

function isGalaksijaPort(p) {
  try {
    const info = p.getInfo();
    return info && info.usbVendorId === GAL_VID && info.usbProductId === GAL_PID;
  } catch (_) { return false; }
}

async function openPort(p, isAuto) {
  if (connecting || connected || !p) return;
  connecting = true;
  setStatus('Povezivanje sa Galaksijom 2.0…', 'busy');
  setHint('Dozvoli pristup serijskom portu Galaksije 2.0 ako te pregledač pita.');
  setScreenHint('Povezivanje…');
  try {
    await p.open({ baudRate: 115200, bufferSize: 4096 });
    port = p;
    writer = port.writable.getWriter();
    connected = true;
    document.body.classList.add('connected');
    setBusy(false);
    videoStarted = false;
    resetPending = false;
    colorExt = false;
    colorHalf = false;
    audioClear();
    unlockAudio();
    writeChain = Promise.resolve();
    setStatus('Povezano — čekam sliku…', 'busy');
    setHint('Pritisni Učitaj .GTP da izabereš program ili kucaj BASIC komande na TV-u.');
    readLoop();
  } catch (err) {
    if (port === p) port = null;
    writer = null;
    connected = false;
    document.body.classList.remove('connected');
    setScreenHint('Klikni TV za povezivanje');
    if (!isAuto) {
      console.error('Ne mogu da se povežem:', err);
      setStatus('Ne mogu da se povežem: ' + err.message, 'err');
      setHint('Klikni TV da pokušaš povezivanje ponovo.');
    } else {
      setStatus('Klikni TV ekran da se povežeš sa Galaksijom 2.0.', 'busy');
      setHint('1. Klikni TV za povezivanje → 2. Učitaj .GTP → 3. Ukucaj RUN + Enter');
    }
  } finally {
    connecting = false;
  }
}

async function connect() {
  if (!('serial' in navigator)) {
    setStatus('Web Serial nije podržan — koristi Chrome, Edge ili Chromium.', 'err');
    return;
  }
  if (requesting || connecting) return;
  requesting = true;
  setStatus('Izaberi USB port Galaksije 2.0 u prozoru pregledača…', 'busy');
  setHint('Izaberi "Galaksija 2.0" na listi portova i klikni Poveži.');
  try {
    const p = await navigator.serial.requestPort();
    requesting = false;
    await openPort(p, false);
  } catch (err) {
    requesting = false;
    port = null; writer = null; connected = false;
    console.error('Ne mogu da se povežem:', err);
    if (err && err.name === 'NotFoundError') {
      setStatus('Serijski port nije izabran — klikni TV da pokušaš ponovo.', 'err');
      setHint('Proveri da je ploča priključena, pa klikni TV da izabereš port.');
    } else {
      setStatus('Ne mogu da se povežem: ' + err.message, 'err');
      setHint('Klikni TV da pokušaš povezivanje ponovo.');
    }
    setScreenHint('Klikni TV za povezivanje');
  }
}

async function autoConnect() {
  if (!('serial' in navigator) || connected || connecting || requesting) return;
  try {
    const ports = await navigator.serial.getPorts();
    if (!ports.length) return;
    // Match Galaksija VID/PID, or accept the only granted port as fallback.
    const p = ports.find(isGalaksijaPort) || (ports.length === 1 ? ports[0] : null);
    if (p) await openPort(p, true);
  } catch (_) { /* needs a first user click / permission */ }
}

async function disconnect() {
  connected = false;
  releaseAll();
  try { if (reader) await reader.cancel(); } catch (_) {}
  try { if (writer) await writer.close(); } catch (_) {}
  try { if (port) await port.close(); } catch (_) {}
  writer = null; reader = null; port = null;
  document.body.classList.remove('connected');
  resetBtn.disabled = true;
  loadBtn.disabled = true;
  ackResolve = null;
  colorExt = false;
  colorHalf = false;
  audioClear();
  setProgress(null);
  setBusy(false);
  resetPending = false;
  setStatus('Prekinuta veza — klikni TV ekran za povezivanje.', 'busy');
  setHint('Ponovo se poveži klikom na TV ekran; program na ploči nastavlja da radi.');
  setScreenHint('Klikni TV za povezivanje');
}

tvEl.addEventListener('click', () => {
  if (!connected && !connecting) connect();
});

resetBtn.addEventListener('click', (e) => {
  e.stopPropagation();
  resetBtn.blur();
  if (connected && !loading) {
    releaseAll();
    resetPending = true;
    setProgress(null);
    setStatus('Resetovanje Galaksije 2.0…', 'busy');
    setHint("Podizanje na originalni @'READY prompt.");
    sendFrame(CMD_RESET, new Uint8Array(0));
    setTimeout(() => {
      if (resetPending && connected) {
        resetPending = false;
        setStatus('Reset poslat — još čekam sliku…', 'err');
        setHint('Proveri USB kabl i klikni TV da se ponovo povežeš ako treba.');
      }
    }, 3000);
  }
});

function parseGtpBytes(bytes) {
  let name = '';
  const writes = [];
  // Modern multi-block GTP: type (u8), len (u32le), payload.
  let pos = 0, ok = true, blocks = 0;
  while (pos + 5 <= bytes.length) {
    const type = bytes[pos];
    const len = (bytes[pos + 1] | (bytes[pos + 2] << 8) |
                 (bytes[pos + 3] << 16) | (bytes[pos + 4] << 24)) >>> 0;
    if (pos + 5 + len > bytes.length) { ok = false; break; }
    const p = pos + 5, end = p + len;
    if (type === 0 || type === 1) {
      if (len < 7 || bytes[p] !== 0xA5) { ok = false; break; }
      const start = bytes[p + 1] | (bytes[p + 2] << 8);
      const stop = bytes[p + 3] | (bytes[p + 4] << 8);
      const size = stop - start;
      // Some tapes carry checksum only; others have checksum + dummy byte.
      if (stop < start || p + 5 + size + 1 > end) { ok = false; break; }
      writes.push({ addr: start, data: bytes.subarray(p + 5, p + 5 + size) });
      blocks++;
    } else if (type === 16) {
      let s = '';
      for (let i = 0; i < len; i++) {
        const c = bytes[p + i];
        if (c === 0) break;
        s += String.fromCharCode(c);
      }
      name = s;
    }
    pos = end;
    if (pos === bytes.length) break;
  }
  if (ok && pos === bytes.length && blocks > 0) return { name, writes };

  // Legacy single-block GTP: 00 <len16> 00 00 A5 <start16> <end16> <data> ...
  if (bytes.length >= 12 && bytes[0] === 0 && bytes[5] === 0xA5) {
    const start = bytes[6] | (bytes[7] << 8);
    const stop = bytes[8] | (bytes[9] << 8);
    if (stop > start && 10 + (stop - start) <= bytes.length) {
      return { name: '', writes: [{ addr: start, data: bytes.subarray(10, 10 + (stop - start)) }] };
    }
  }
  throw new Error('Neprepoznat .GTP format');
}

async function loadGtp(bytes, filename) {
  const parsed = parseGtpBytes(bytes);
  const label = parsed.name || filename;
  const total = parsed.writes.reduce((n, w) => n + w.data.length, 0);
  resetPending = false;
  setProgress(0);
  setStatus(`Učitavam ${label} — 0% (0 / ${formatBytes(total)})`, 'busy');
  setHint('Prenosim program na Galaksiju 2.0 preko USB-a…');
  let done = 0;
  for (const w of parsed.writes) {
    for (let off = 0; off < w.data.length; off += 1024) {
      const chunk = w.data.subarray(off, Math.min(off + 1024, w.data.length));
      const addr = (w.addr + off) & 0xFFFF;
      const payload = new Uint8Array(2 + chunk.length);
      payload[0] = addr & 0xFF;
      payload[1] = (addr >> 8) & 0xFF;
      payload.set(chunk, 2);
      await sendFrameAck(CMD_WRITE_MEM, payload);
      done += chunk.length;
      const frac = total ? done / total : 1;
      setProgress(frac);
      setStatus(`Učitavam ${label} — ${Math.round(frac * 100)}% (${formatBytes(done)} / ${formatBytes(total)})`, 'busy');
    }
  }
  await sendFrameAck(CMD_WARM_START, new Uint8Array(0));
  setProgress(null);
  setStatus(`Učitano ${label} (${formatBytes(done)}) — sada ukucaj RUN i pritisni Enter.`, 'ok');
  setHint('Program je u RAM-u. Ukucaj RUN + Enter na TV-u; Esc (BRK) izlazi iz većine 2.0 igara.');
}

loadBtn.addEventListener('click', (e) => {
  e.stopPropagation();
  loadBtn.blur();
  if (connected) fileEl.click();
});

manualBtn.addEventListener('click', (e) => {
  e.stopPropagation();
  manualBtn.blur();
  window.open('PROGRAMMING.HTML', '_blank');
});

fileEl.addEventListener('change', async () => {
  const file = fileEl.files && fileEl.files[0];
  fileEl.value = '';
  if (!file || !connected || loading) return;
  setBusy(true);
  setStatus(`Čitam ${file.name}…`, 'busy');
  setHint('Proveravam .GTP datoteku pre prenosa na Galaksiju 2.0.');
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    if (!connected) throw new Error('uređaj je odspojen');
    await loadGtp(bytes, file.name);
  } catch (err) {
    console.error('Učitavanje nije uspelo:', err.message);
    setProgress(null);
    setStatus('Učitavanje nije uspelo: ' + err.message, 'err');
    setHint('Izaberi ispravan Galaksija .GTP program i ne prekidaj USB vezu.');
  } finally {
    setBusy(false);
  }
});

navigator.serial?.addEventListener('disconnect', () => {
  if (connected) disconnect();
});

navigator.serial?.addEventListener('connect', (e) => {
  if (!connected && isGalaksijaPort(e.target)) openPort(e.target, true);
});

if (!('serial' in navigator)) {
  setStatus('Web Serial nije podržan — otvori ovu stranicu u Chrome, Edge ili Chromium.', 'err');
  setHint('Web Serial je potreban za povezivanje sa Galaksija 2.0 USB uređajem.');
  setScreenHint('Web Serial nije dostupan');
} else {
  setStatus('Klikni TV ekran da se povežeš sa Galaksijom 2.0.', 'busy');
  setHint('1. Klikni TV za povezivanje → 2. Učitaj .GTP → 3. Ukucaj RUN + Enter');
}
loadFont();
autoConnect();
setInterval(() => {
  if (!connected && !connecting && !requesting) autoConnect();
}, 1500);
frameLoop();
