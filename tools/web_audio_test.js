#!/usr/bin/env node
// Headless-browser regression test: load the real web app from file:// (the
// GALAKSIJA2 USB drive path) and verify that its AudioWorklet module loads and
// the AudioWorkletNode can be created and posted audio. Catches the file://
// restriction where blob: worklet URLs fail with AbortError.
'use strict';

const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { pathToFileURL } = require('url');

const ROOT = path.resolve(__dirname, '..');
const WEB = path.join(ROOT, 'web');

function findBrowser() {
  if (process.env.BROWSER && fs.existsSync(process.env.BROWSER)) {
    return process.env.BROWSER;
  }
  const names = ['brave', 'brave-browser', 'chromium', 'chromium-browser',
    'google-chrome', 'google-chrome-stable'];
  const dirs = (process.env.PATH || '').split(path.delimiter).filter(Boolean);
  for (const d of dirs) {
    for (const n of names) {
      const p = path.join(d, n);
      try { fs.accessSync(p, fs.constants.X_OK); return p; } catch (_) {}
    }
  }
  for (const p of ['/opt/brave-bin/brave', '/usr/bin/chromium',
    '/usr/bin/google-chrome']) {
    try { fs.accessSync(p, fs.constants.X_OK); return p; } catch (_) {}
  }
  return null;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function main() {
  const browser = findBrowser();
  if (!browser) {
    console.log('web audio test: SKIP (no Chromium/Brave browser found)');
    return 0;
  }
  if (typeof WebSocket === 'undefined' || typeof fetch === 'undefined') {
    console.log('web audio test: SKIP (Node lacks WebSocket/fetch)');
    return 0;
  }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'galwebtest-'));
  let child = null;
  let ws = null;
  try {
    const fontJs = pathToFileURL(path.join(WEB, 'fontdata.js')).href;
    const appJs = pathToFileURL(path.join(WEB, 'app.js')).href;
    const page = `<!doctype html><body>
<canvas id="screen" width="256" height="208"></canvas>
<div class="tv"></div><div id="status"></div>
<button id="reset"></button><button id="load"></button>
<button id="manual"></button><input id="file" type="file">
<script>
window.__events = [];
window.__errors = [];
window.addEventListener('error', e => window.__errors.push('error: ' + e.message));
const origConsoleError = console.error;
console.error = (...a) => {
  window.__errors.push(a.map(String).join(' '));
  origConsoleError.apply(console, a);
};
const OrigAC = window.AudioContext;
function WrappedAC(...args) {
  const ctx = new OrigAC(...args);
  window.__ctx = ctx;
  if (ctx.audioWorklet) {
    const orig = ctx.audioWorklet.addModule.bind(ctx.audioWorklet);
    ctx.audioWorklet.addModule = (url) => {
      window.__moduleUrl = String(url).slice(0, 80);
      return orig(url).then(r => { window.__addOk = true; return r; },
                          e => { window.__addErr = String(e); throw e; });
    };
  }
  return ctx;
}
WrappedAC.prototype = OrigAC.prototype;
Object.defineProperty(window, 'AudioContext', { value: WrappedAC, configurable: true, writable: true });
const OrigNode = window.AudioWorkletNode;
function WrappedNode(...args) {
  const n = new OrigNode(...args);
  window.__node = n;
  window.__nodeName = args[1];
  return n;
}
WrappedNode.prototype = OrigNode.prototype;
Object.defineProperty(window, 'AudioWorkletNode', { value: WrappedNode, configurable: true, writable: true });
window.requestAnimationFrame = () => 0;
window.setInterval = () => 0;
</script>
<script src="${fontJs}"></script>
<script src="${appJs}"></script>
</body>`;
    const pagePath = path.join(tmp, 'test.html');
    fs.writeFileSync(pagePath, page);
    const profile = path.join(tmp, 'profile');
    child = spawn(browser, [
      '--headless=new', '--no-sandbox', '--disable-gpu',
      '--autoplay-policy=no-user-gesture-required',
      '--remote-debugging-port=0', '--user-data-dir=' + profile,
      'about:blank',
    ], { stdio: ['ignore', 'ignore', 'ignore'] });

    const portFile = path.join(profile, 'DevToolsActivePort');
    let port = null;
    for (let i = 0; i < 200; i++) {
      if (fs.existsSync(portFile)) {
        const lines = fs.readFileSync(portFile, 'utf8').trim().split('\n');
        if (lines[0]) { port = Number(lines[0]); break; }
      }
      await sleep(50);
    }
    if (!port) throw new Error('browser did not expose DevTools port');

    let target = null;
    for (let i = 0; i < 50 && !target; i++) {
      try {
        const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
        target = list.find(t => t.type === 'page');
      } catch (_) {}
      if (!target) await sleep(50);
    }
    if (!target) throw new Error('no browser page target');

    ws = new WebSocket(target.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      ws.onopen = resolve;
      ws.onerror = () => reject(new Error('DevTools WebSocket failed'));
    });
    let nextId = 1;
    const pending = new Map();
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && pending.has(msg.id)) {
        const { resolve, reject } = pending.get(msg.id);
        pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message));
        else resolve(msg.result);
      }
    };
    const cdp = (method, params = {}) => new Promise((resolve, reject) => {
      const id = nextId++;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });

    await cdp('Page.enable');
    await cdp('Page.navigate', { url: pathToFileURL(pagePath).href });
    let loaded = false;
    for (let i = 0; i < 100 && !loaded; i++) {
      await sleep(50);
      try {
        const r = await cdp('Runtime.evaluate', {
          expression: "location.href.indexOf('test.html') >= 0 && document.readyState === 'complete'",
          returnByValue: true,
        });
        loaded = r.result && r.result.value === true;
      } catch (_) {}
    }
    if (!loaded) throw new Error('test page did not load');

    const expr = `(async () => {
      const sleep = ms => new Promise(r => setTimeout(r, ms));
      window.dispatchEvent(new Event('pointerdown'));
      const start = Date.now();
      while (Date.now() - start < 4000) {
        if (window.__addErr) return { ok: false, detail: 'addModule: ' + window.__addErr };
        if (window.__node && window.__ctx) {
          let posted = false;
          try {
            const samples = new Float32Array(441).fill(0.25);
            window.__node.port.postMessage(samples, [samples.buffer]);
            posted = true;
          } catch (e) {
            return { ok: false, detail: 'postMessage: ' + e };
          }
          await sleep(120);
          return {
            ok: window.__ctx.state === 'running' && posted,
            detail: 'ctx=' + window.__ctx.state + ' node=' + window.__nodeName +
              ' url=' + (window.__moduleUrl || '').slice(0, 20) + ' post=' + posted,
          };
        }
        await sleep(50);
      }
      return {
        ok: false,
        detail: 'timeout addOk=' + !!window.__addOk + ' node=' + !!window.__node +
          ' ctx=' + (window.__ctx && window.__ctx.state) +
          ' err=' + (window.__addErr || '') + ' url=' + (window.__moduleUrl || '') +
          ' errors=' + (window.__errors || []).join('|'),
      };
    })()`;
    const res = await cdp('Runtime.evaluate', {
      expression: expr, awaitPromise: true, returnByValue: true,
    });
    if (res.exceptionDetails) {
      throw new Error(res.exceptionDetails.text || 'page exception');
    }
    const value = res.result && res.result.value;
    if (!value) throw new Error('no evaluation result');
    console.log('web audio test: ' + (value.ok ? 'PASS' : 'FAIL') + ' — ' + value.detail);
    return value.ok ? 0 : 1;
  } catch (err) {
    console.log('web audio test: FAIL — ' + err.message);
    return 1;
  } finally {
    try { if (ws) ws.close(); } catch (_) {}
    try { if (child) child.kill('SIGKILL'); } catch (_) {}
    try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (_) {}
  }
}

main().then((code) => process.exit(code));
