// Browser-only video engine (Mediabunny / WebCodecs). No network, no API: everything runs on the user's device.
import {
  Input, BlobSource, ALL_FORMATS, Output, Mp4OutputFormat, BufferTarget, CanvasSink, CanvasSource,
  AudioBufferSink, AudioBufferSource, getFirstEncodableVideoCodec, canEncodeAudio, QUALITY_HIGH,
} from 'mediabunny';

export const ASPECTS = { orig: null, '9:16': [1080, 1920], '1:1': [1080, 1080], '4:5': [1080, 1350] };
export const supported = () => typeof VideoEncoder === 'function' && typeof AudioEncoder === 'function' && typeof OffscreenCanvas === 'function';

export async function probe(file) {
  const input = new Input({ source: new BlobSource(file), formats: ALL_FORMATS });
  const v = await input.getPrimaryVideoTrack();
  if (!v) throw new Error('no-video');
  const a = await input.getPrimaryAudioTrack();
  return { kind: 'video', input, v, a, width: await v.getDisplayWidth(), height: await v.getDisplayHeight(), duration: await input.computeDuration(), hasAudio: !!a };
}

/** A photo becomes a clip too (slideshow / Ken Burns). Large photos are scaled down once, here. */
export async function probeImage(file) {
  let bmp = await createImageBitmap(file);
  const k = Math.min(1, 2160 / Math.max(bmp.width, bmp.height));
  if (k < 1) { const s = await createImageBitmap(bmp, { resizeWidth: Math.round(bmp.width * k), resizeHeight: Math.round(bmp.height * k), resizeQuality: 'high' }); bmp.close(); bmp = s; }
  return { kind: 'image', bmp, width: bmp.width, height: bmp.height, duration: 30, hasAudio: false };
}

export function outSize(w, h, aspect) {
  const even = (n) => Math.max(2, Math.round(n / 2) * 2);
  const fixed = ASPECTS[aspect];
  if (fixed) return fixed;
  const k = Math.min(1, 1920 / Math.max(w, h));
  return [even(w * k), even(h * k)];
}

export const filterCss = (f) => `brightness(${f.b}) contrast(${f.c}) saturate(${f.s}) grayscale(${f.g || 0}) sepia(${f.sep || 0})`;

const RTL = /[\u0590-\u08FF]/;
const ease = (x) => 1 - (1 - x) ** 3;
const back = (x) => { const c = 1.7; return 1 + (c + 1) * (x - 1) ** 3 + c * (x - 1) ** 2; };

function wrap(ctx, text, maxW) {
  const lines = [];
  for (const para of String(text).split('\n')) {
    let line = '';
    for (const w of para.split(/\s+/).filter(Boolean)) {
      const next = line ? line + ' ' + w : w;
      if (line && ctx.measureText(next).width > maxW) { lines.push(line); line = w; } else line = next;
    }
    if (line) lines.push(line);
  }
  return lines;
}

/* ---------- subtitles ----------
   Markup inside a subtitle line:  *key*  **huge**  [boxed words]  _underlined_   |  = new line.
   sub = {s, e, t, w?:[[start,end] per word]}; w comes from speech sync, otherwise words are spread by length. */
const CLOSE = { xl: '**', key: '*', box: ']', ul: '_' };
const TAIL = /[.!?؟،,:;…»)"']*$/;
export function parseMarks(t) {
  const toks = [], breaks = new Set();
  let mode = '', g = 0;
  for (const raw of String(t || '').replace(/\|/g, ' | ').replace(/\n/g, ' | ').split(/\s+/)) {
    if (!raw) continue;
    if (raw === '|') { breaks.add(toks.length); continue; }
    let w = raw, k = mode;
    if (!mode) {
      if (w.startsWith('**') && w.length > 2) { mode = k = 'xl'; w = w.slice(2); }
      else if (w.startsWith('*') && w.length > 1) { mode = k = 'key'; w = w.slice(1); }
      else if (w.startsWith('[') && w.length > 1) { mode = k = 'box'; w = w.slice(1); g++; }
      else if (w.startsWith('_') && w.length > 1) { mode = k = 'ul'; w = w.slice(1); }
    }
    if (mode) {
      const tail = w.match(TAIL)[0], body = w.slice(0, w.length - tail.length);
      if (body.endsWith(CLOSE[mode])) { w = body.slice(0, -CLOSE[mode].length) + tail; mode = ''; }
    }
    if (w) toks.push({ w, k, g: k === 'box' ? g : 0 });
  }
  return { toks, breaks };
}
export const plainSub = (t) => { const { toks, breaks } = parseMarks(t); return toks.map((x, i) => (i && breaks.has(i) ? '\n' : i ? ' ' : '') + x.w).join(''); };

/** Start time of each word: exact (speech sync) when the word count still matches, else spread by length over 80% of the line. */
function wordStarts(sub, toks) {
  if (Array.isArray(sub.w) && sub.w.length === toks.length) return sub.w.map((x) => +x[0]);
  const lens = toks.map((x) => Math.max(2, x.w.length)), all = lens.reduce((a, b) => a + b, 0) || 1, span = (sub.e - sub.s) * 0.8;
  let c = 0;
  return lens.map((l) => { const v = sub.s + span * c / all; c += l; return v; });
}

function drawClassic(ctx, W, H, cur, st) {
  const fs = Math.round(Math.min(W, H) * st.size / 100), lh = fs * 1.45, maxW = W * 0.86, padX = fs * 0.5;
  ctx.save();
  ctx.font = `700 ${fs}px Vazirmatn, sans-serif`;
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
  const lines = [];
  for (const s of cur) { const txt = plainSub(s.t), dir = RTL.test(txt) ? 'rtl' : 'ltr'; ctx.direction = dir; for (const l of wrap(ctx, txt, maxW)) lines.push([l, dir]); }
  const block = lines.length * lh;
  const top = st.pos === 'top' ? H * 0.12 : st.pos === 'middle' ? (H - block) / 2 : H * 0.80 - block;
  lines.forEach(([txt, dir], i) => {
    const y = top + lh * i + lh / 2;
    ctx.direction = dir;
    if (st.bg) {
      const w = ctx.measureText(txt).width + padX * 2, h = lh * 0.92;
      ctx.fillStyle = 'rgba(0,0,0,.6)';
      ctx.beginPath(); ctx.roundRect(W / 2 - w / 2, y - h / 2, w, h, fs * 0.28); ctx.fill();
    } else {
      ctx.strokeStyle = 'rgba(0,0,0,.85)'; ctx.lineWidth = Math.max(3, fs * 0.14); ctx.strokeText(txt, W / 2, y);
    }
    ctx.fillStyle = st.color; ctx.fillText(txt, W / 2, y);
  });
  ctx.restore();
}

/* kinetic styles (red / gold): words build up one by one into a 1-4 line block; the layout is fixed for the whole block so
   earlier words never move; big words get their own line; the whole block blurs out at the end. */
const TIER = { '': [1, 700], key: [1.75, 900], xl: [2.5, 900], box: [1.05, 900], ul: [1.05, 900] };
const isBig = (k) => k === 'key' || k === 'xl';
const LAYOUT = new WeakMap();
function kineticLayout(ctx, W, H, sub, st) {
  const key = `${W}x${H}|${st.size}|${st.align}|${st.pos}|${sub.t}`, hit = LAYOUT.get(sub);
  if (hit && hit.key === key) return hit.L;
  const { toks, breaks } = parseMarks(sub.t), rtl = RTL.test(sub.t), base = Math.min(W, H) * st.size / 100, maxW = W * 0.84, sp = base * 0.3;
  const lines = [];
  let cur = null;
  ctx.save(); ctx.direction = rtl ? 'rtl' : 'ltr';
  toks.forEach((tk, i) => {
    const [m, wt] = TIER[tk.k] || TIER[''];
    let fs = base * m;
    ctx.font = `${wt} ${fs}px Vazirmatn, sans-serif`;
    let w = ctx.measureText(tk.w).width;
    if (w > maxW) { fs *= maxW / w; w = maxW; }
    const prev = cur && cur.words[cur.words.length - 1];
    const gap = sp + ((tk.k === 'box') !== (prev && prev.k === 'box') || (tk.k === 'box' && prev && prev.g !== tk.g) ? fs * 0.5 : 0);   // room for a box edge
    if (!cur || breaks.has(i) || isBig(prev.k) !== isBig(tk.k) || cur.w + gap + w > maxW) { cur = { words: [], w: 0, h: 0 }; lines.push(cur); } else cur.w += gap;
    cur.words.push({ ...tk, i, fs, wt, ww: w, at: cur.w }); cur.w += w; cur.h = Math.max(cur.h, fs * 1.2);
  });
  ctx.restore();
  const blockH = lines.reduce((a, l) => a + l.h, 0);
  let y = st.pos === 'top' ? H * 0.14 : st.pos === 'middle' ? (H - blockH) / 2 : H * 0.79 - blockH;
  if (rtl) {   // a run of Latin words inside a Persian line reads left-to-right ("Registered Nurse"): mirror it in place
    const latin = (w) => /[A-Za-z0-9]/.test(w) && !RTL.test(w);
    for (const l of lines) {
      for (let a = 0; a < l.words.length; a++) {
        if (!latin(l.words[a].w)) continue;
        let b = a;
        while (b + 1 < l.words.length && latin(l.words[b + 1].w)) b++;
        if (b > a) { const s0 = l.words[a].at, s1 = l.words[b].at + l.words[b].ww; for (let k = a; k <= b; k++) l.words[k].at = s0 + s1 - (l.words[k].at + l.words[k].ww); }
        a = b;
      }
    }
  }
  for (const l of lines) {
    l.y = y + l.h / 2; y += l.h;
    const edge = st.align === 'center' ? (rtl ? (W + l.w) / 2 : (W - l.w) / 2) : rtl ? W * 0.92 : W * 0.08;
    for (const wd of l.words) wd.cx = rtl ? edge - wd.at - wd.ww / 2 : edge + wd.at + wd.ww / 2;
  }
  const L = { lines, toks, rtl, base };
  LAYOUT.set(sub, { key, L });
  return L;
}
/** k > 0 mixes towards white, k < 0 towards black. */
const tint = (hex, k) => { const n = parseInt(String(hex).slice(1), 16) || 0, c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(k >= 0 ? v + (255 - v) * k : v * (1 + k))); return `rgb(${c.join(',')})`; };
const clamp01 = (x) => Math.min(1, Math.max(0, x));

function drawKinetic(ctx, W, H, sub, t, st) {
  const L = kineticLayout(ctx, W, H, sub, st), ts = wordStarts(sub, L.toks), gold = st.style === 'gold';
  const brand = st.brand || (gold ? '#f2c14e' : '#c8282d');
  const out = clamp01((sub.e - t) / 0.2), outBlur = (1 - out) * L.base * 0.12;
  ctx.save();
  ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.direction = L.rtl ? 'rtl' : 'ltr';
  for (const line of L.lines) {
    // boxes first: each [group] grows with its revealed words
    const groups = new Map();
    for (const wd of line.words) {
      if (wd.k !== 'box' || t < ts[wd.i]) continue;
      const g = groups.get(wd.g) || { a: Infinity, b: -Infinity, fs: wd.fs, t0: ts[wd.i] };
      g.a = Math.min(g.a, wd.cx - wd.ww / 2); g.b = Math.max(g.b, wd.cx + wd.ww / 2); g.t0 = Math.min(g.t0, ts[wd.i]); groups.set(wd.g, g);
    }
    for (const g of groups.values()) {
      const p = ease(clamp01((t - g.t0) / 0.22)), padX = g.fs * 0.35, h = g.fs * 1.32, x = g.a - padX, w = (g.b - g.a + padX * 2);
      ctx.save(); ctx.globalAlpha = out; ctx.filter = outBlur > 0.3 ? `blur(${outBlur.toFixed(1)}px)` : 'none';
      ctx.fillStyle = brand;
      const ww = w * p, x0 = L.rtl ? x + w - ww : x;   // wipes in from the reading side
      ctx.beginPath();
      if (gold) { const sk = h * 0.18; ctx.moveTo(x0 + sk, line.y - h / 2); ctx.lineTo(x0 + ww + sk, line.y - h / 2); ctx.lineTo(x0 + ww - sk, line.y + h / 2); ctx.lineTo(x0 - sk, line.y + h / 2); ctx.closePath(); }
      else ctx.roundRect(x0, line.y - h / 2, ww, h, g.fs * 0.18);
      ctx.fill(); ctx.restore();
    }
    for (const wd of line.words) {
      const age = t - ts[wd.i];
      if (age < 0) continue;
      const big = isBig(wd.k), p = clamp01(age / (big ? 0.28 : 0.18)), e = ease(p);
      const blur = (1 - p) * wd.fs * (big ? 0.2 : 0.14) + outBlur;
      const dy = big ? (1 - e) * wd.fs * 0.55 : gold ? (1 - e) * wd.fs * 0.18 : 0, sc = big || gold ? 1 : 1 + 0.2 * (1 - e);
      ctx.save();
      ctx.globalAlpha = Math.min(e, out);
      ctx.filter = blur > 0.3 ? `blur(${blur.toFixed(1)}px)` : 'none';
      ctx.font = `${wd.wt} ${wd.fs}px Vazirmatn, sans-serif`;
      ctx.translate(wd.cx, line.y + dy); ctx.scale(sc, sc);
      if (wd.k !== 'box') { ctx.shadowColor = 'rgba(0,0,0,.6)'; ctx.shadowBlur = wd.fs * (big ? 0.3 : 0.4); ctx.shadowOffsetY = wd.fs * 0.05; }
      let fill = st.color || '#fff';
      if (wd.k === 'box') fill = gold ? '#0b1d3a' : '#fff';
      else if (big && gold) { const gr = ctx.createLinearGradient(0, -wd.fs / 2, 0, wd.fs / 2); gr.addColorStop(0, tint(brand, 0.8)); gr.addColorStop(0.5, brand); gr.addColorStop(1, tint(brand, -0.38)); fill = gr; }
      ctx.fillStyle = fill; ctx.fillText(wd.w, 0, 0);
      if (big && gold && age > 0.45 && age < 0.75) { ctx.shadowColor = 'transparent'; ctx.globalAlpha = Math.min(out, Math.sin(Math.PI * (age - 0.45) / 0.3) * 0.7); ctx.fillStyle = '#fff'; ctx.fillText(wd.w, 0, 0); }
      ctx.restore();
      if (wd.k === 'ul') {
        const q = ease(clamp01((age - 0.12) / 0.35)), y = line.y + wd.fs * 0.58, len = wd.ww * q;
        ctx.save(); ctx.globalAlpha = out; ctx.strokeStyle = brand; ctx.lineWidth = Math.max(2, wd.fs * 0.12); ctx.lineCap = 'round';
        const x1 = L.rtl ? wd.cx + wd.ww / 2 : wd.cx - wd.ww / 2;
        ctx.beginPath(); ctx.moveTo(x1, y); ctx.lineTo(L.rtl ? x1 - len : x1 + len, y); ctx.stroke(); ctx.restore();
      }
    }
  }
  ctx.restore();
}

// Draws the subtitles active at time t (output timeline, seconds). Same code for preview overlay and export.
export function drawSubs(ctx, W, H, subs, t, st) {
  const cur = subs.filter((s) => t >= s.s && t < s.e && String(s.t).trim());
  if (!cur.length) return;
  if (st.style === 'red' || st.style === 'gold') { for (const s of cur) drawKinetic(ctx, W, H, s, t, st); return; }
  drawClassic(ctx, W, H, cur, st);
}

/** Look extras drawn over the picture: dark shade at the bottom (text reads without boxes), floating dust. */
const frac = (x) => x - Math.floor(x);
export function drawFx(ctx, W, H, t, fx) {
  if (!fx) return;
  if (fx.shade) {
    const g = ctx.createLinearGradient(0, H * 0.38, 0, H);
    g.addColorStop(0, 'rgba(4,10,28,0)'); g.addColorStop(1, 'rgba(4,10,28,.8)');
    ctx.fillStyle = g; ctx.fillRect(0, H * 0.38, W, H * 0.62);
  }
  if (fx.dust) {
    const S = Math.min(W, H) / 1080;
    ctx.save(); ctx.fillStyle = '#fff';
    for (let i = 0; i < 70; i++) {
      const r1 = frac(Math.sin(i * 12.9898) * 43758.5453), r2 = frac(Math.sin(i * 78.233) * 12345.678), r3 = frac(Math.sin(i * 39.425) * 24634.6345);
      const x = ((r1 * W + Math.sin(t * 0.35 + i) * 24 * S + t * 10 * S * (r2 - 0.5)) % W + W) % W;
      const y = ((r2 * H - t * (8 + 22 * r3) * S) % H + H) % H;
      ctx.globalAlpha = 0.15 + 0.45 * Math.abs(Math.sin(t * (0.5 + r3) + i));
      ctx.beginPath(); ctx.arc(x, y, (0.7 + 2.3 * r3 * r3) * S * 2, 0, Math.PI * 2); ctx.fill();
    }
    ctx.restore();
  }
}

/* ---------- overlay layers: text, emoji sticker, logo/image ---------- */
export const ANIMS = { none: 'بدون', fade: 'محو', slide: 'لغزش از پایین', zoom: 'بزرگ‌شدن', pop: 'پرشی', type: 'تایپ‌شونده' };
const IN = 0.45, OUT = 0.3;

/** Returns {alpha, scale, dy, reveal} for a layer at time t. still = paused preview: show the settled state so it can be edited. */
function animState(l, t, still) {
  const a = still ? 'none' : l.anim || 'none', d = l.e - l.s;
  const pi = Math.min(1, (t - l.s) / Math.min(IN, d / 2)), po = Math.min(1, (l.e - t) / Math.min(OUT, d / 2));
  const st = { alpha: 1, scale: 1, dy: 0, reveal: 1 };
  if (a === 'none') return st;
  if (a === 'type') { st.reveal = Math.min(1, (t - l.s) / Math.max(0.3, Math.min(d * 0.6, String(l.text || '').length * 0.06))); st.alpha = Math.min(1, po * 1.5); return st; }
  st.alpha = Math.min(ease(pi), ease(po));
  if (a === 'slide') st.dy = (1 - ease(pi)) * 0.08;
  if (a === 'zoom') st.scale = 0.6 + 0.4 * ease(pi);
  if (a === 'pop') { st.scale = pi < 1 ? Math.max(0.01, back(pi)) : 1; st.alpha = Math.min(1, pi * 3, ease(po)); }
  return st;
}

/** Draws every layer visible at t; records each one's box (canvas px) in l._box for hit-testing in the editor. */
export function drawLayers(ctx, W, H, layers, t, still) {
  const S = Math.min(W, H);
  for (const l of layers) {
    if (!(t >= l.s && t < l.e)) { l._box = null; continue; }
    const an = animState(l, t, still);
    if (an.alpha <= 0.001) { l._box = null; continue; }
    const cx = l.x * W, cy = (l.y + an.dy) * H, size = l.size * S;
    ctx.save();
    ctx.globalAlpha = an.alpha;
    ctx.translate(cx, cy); ctx.scale(an.scale, an.scale);
    if (l.type === 'text') {
      const fs = size * 0.32;
      ctx.font = `${l.weight || 800} ${fs}px Vazirmatn, sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
      ctx.direction = RTL.test(l.text) ? 'rtl' : 'ltr';
      let lines = wrap(ctx, l.text || '', W * 0.88);
      if (an.reveal < 1) { const all = lines.join('\n'), n = Math.ceil(all.length * an.reveal); lines = all.slice(0, n).split('\n'); }
      const lh = fs * 1.35, bw = Math.max(...wrap(ctx, l.text || '', W * 0.88).map((x) => ctx.measureText(x).width), fs) + fs * 0.9, bh = lines.length * lh + fs * 0.5;
      const full = wrap(ctx, l.text || '', W * 0.88).length * lh + fs * 0.5;
      if (l.style === 'box') { ctx.fillStyle = l.bg || '#000'; ctx.beginPath(); ctx.roundRect(-bw / 2, -full / 2, bw, full, fs * 0.35); ctx.fill(); }
      lines.forEach((txt, i) => {
        const y = -full / 2 + fs * 0.25 + lh * i + lh / 2;
        if (l.style === 'outline') { ctx.strokeStyle = l.bg || '#000'; ctx.lineWidth = Math.max(3, fs * 0.16); ctx.strokeText(txt, 0, y); }
        if (l.style === 'shadow') { ctx.shadowColor = 'rgba(0,0,0,.55)'; ctx.shadowBlur = fs * 0.35; ctx.shadowOffsetY = fs * 0.08; }
        ctx.fillStyle = l.color || '#fff'; ctx.fillText(txt, 0, y);
        ctx.shadowColor = 'transparent';
      });
      l._box = [cx - bw / 2, cy - full / 2, bw, full];
    } else if (l.type === 'emoji') {
      ctx.font = `${size * 0.8}px "Noto Color Emoji","Apple Color Emoji","Segoe UI Emoji",sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(l.text, 0, size * 0.04);
      l._box = [cx - size / 2, cy - size / 2, size, size];
    } else if (l.type === 'image' && l.bmp) {
      const k = size / Math.max(l.bmp.width, l.bmp.height), w = l.bmp.width * k, h = l.bmp.height * k;
      if (l.round) { ctx.beginPath(); ctx.arc(0, 0, Math.min(w, h) / 2, 0, Math.PI * 2); ctx.clip(); }
      ctx.drawImage(l.bmp, -w / 2, -h / 2, w, h);
      l._box = [cx - w / 2, cy - h / 2, w, h];
    }
    ctx.restore();
  }
}

/** Instagram reels UI covers these parts of a 9:16 frame (preview only, never exported). */
export function drawSafe(ctx, W, H) {
  ctx.save();
  ctx.fillStyle = 'rgba(220,38,38,.18)'; ctx.strokeStyle = 'rgba(220,38,38,.8)'; ctx.setLineDash([6, 5]); ctx.lineWidth = 1.5;
  const zones = [[0, 0, W, H * 0.13], [0, H * 0.75, W, H * 0.25], [W * 0.84, H * 0.42, W * 0.16, H * 0.33]];
  for (const z of zones) { ctx.fillRect(...z); ctx.strokeRect(...z); }
  ctx.restore();
}

async function ensureAac() {
  if (await canEncodeAudio('aac')) return;
  (await import('@mediabunny/aac-encoder')).registerAacEncoder(); // wasm fallback for browsers without a native AAC encoder
}

export const TRANS = { none: 'برش ساده', fade: 'محو تدریجی', dip: 'محو به سیاه', flash: 'فلاش سفید', slide: 'لغزش', push: 'هل‌دادن', up: 'لغزش به بالا', wipe: 'پرده', circle: 'دایره', zoom: 'زوم', blur: 'محو با تاری' };
export const MAX_TOTAL = 600; // seconds: the whole mix is built in memory (~230 MB at 10 min)
export const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2];
const FPS = 30, SR = 48000;
export const len = (c) => (c.trim[1] - c.trim[0]) / (c.speed || 1);

/** Timeline layout. d[i] = overlap between clip i and i+1 (never more than half of either clip), S[i] = start of clip i on the output. */
export function plan(clips) {
  const n = clips.length;
  const d = clips.map((c, i) => (i < n - 1 && c.tr && c.tr.type !== 'none') ? Math.max(0, Math.min(c.tr.dur, len(c) * 0.5, len(clips[i + 1]) * 0.5)) : 0);
  const S = [0];
  for (let i = 0; i < n - 1; i++) S.push(S[i] + len(clips[i]) - d[i]);
  return { d, S, total: n ? S[n - 1] + len(clips[n - 1]) : 0 };
}

export async function thumb(info, t) {
  const c = document.createElement('canvas'); c.width = 192; c.height = 128;
  const g = c.getContext('2d');
  if (info.kind === 'image') { const k = Math.max(192 / info.width, 128 / info.height); g.drawImage(info.bmp, (192 - info.width * k) / 2, (128 - info.height * k) / 2, info.width * k, info.height * k); return c.toDataURL('image/jpeg', 0.72); }
  const sink = new CanvasSink(info.v, { width: 192, height: 128, fit: 'cover' });
  const r = await sink.getCanvas(Math.min(Math.max(0, t), Math.max(0, info.duration - 0.05)));
  if (!r) return '';
  g.drawImage(r.canvas, 0, 0);
  return c.toDataURL('image/jpeg', 0.72);
}

/* ---------- audio analysis: speech segments (silence removal) ---------- */
/** Returns [[a,b],...] parts of trim that contain sound. Silence = quieter than the clip's own noise floor + 10 dB for >= minGap s. */
export async function speechParts(info, trim, { minGap = 0.6, pad = 0.15 } = {}) {
  if (!info.hasAudio) return [trim];
  const win = 0.02, env = [];
  for await (const { buffer, timestamp } of new AudioBufferSink(info.a).buffers(trim[0], trim[1])) {
    const ch = buffer.getChannelData(0), n = Math.max(1, Math.round(buffer.sampleRate * win));
    for (let i = 0; i < ch.length; i += n) {
      let s = 0; const e = Math.min(ch.length, i + n);
      for (let j = i; j < e; j++) s += ch[j] * ch[j];
      env.push([timestamp + i / buffer.sampleRate, 10 * Math.log10(s / (e - i) + 1e-10)]);
    }
  }
  if (env.length < 10) return [trim];
  const sorted = env.map((x) => x[1]).sort((a, b) => a - b);
  const thr = Math.min(-25, Math.max(-50, sorted[Math.floor(sorted.length * 0.15)] + 10));
  const parts = []; let start = null, lastLoud = null;
  for (const [t, db] of env) {
    if (db > thr) { if (start === null) start = t; lastLoud = t + win; }
    else if (start !== null && t - lastLoud >= minGap) { parts.push([start, lastLoud]); start = null; }
  }
  if (start !== null) parts.push([start, lastLoud]);
  const out = parts.map(([a, b]) => [Math.max(trim[0], a - pad), Math.min(trim[1], b + pad)]).filter(([a, b]) => b - a >= 0.3);
  for (let i = out.length - 1; i > 0; i--) if (out[i][0] <= out[i - 1][1]) { out[i - 1][1] = out[i][1]; out.splice(i, 1); }
  return out.length ? out : [trim];
}

/** Sequential frame reader: frames are consumed in order, only the current and the next one are kept. */
function reader(sink, a, b) {
  const it = sink.canvases(a, b);
  let cur = null, next = null, started = false;
  const adv = async () => { const r = await it.next(); return r.done ? null : r.value; };
  return {
    async at(ts) {
      if (!started) { started = true; cur = await adv(); next = cur ? await adv() : null; }
      while (next && next.timestamp <= ts) { cur = next; next = await adv(); }
      return cur ? cur.canvas : null;
    },
    close() { it.return?.(); },
  };
}

/** Paints one clip's frame (video canvas or photo) into a W x H canvas: crop-to-fill or fit with a blurred background, filter, Ken Burns. */
function painter(W, H, fit, filter) {
  const small = new OffscreenCanvas(Math.max(2, Math.round(W / 12)), Math.max(2, Math.round(H / 12))), sg = small.getContext('2d');
  return (g, src, sw, sh, kb) => {
    g.fillStyle = '#000'; g.fillRect(0, 0, W, H);
    if (!src) return;
    const z = kb ? kb.z : 1, px = kb ? kb.px : 0, py = kb ? kb.py : 0;
    const cover = Math.max(W / sw, H / sh), contain = Math.min(W / sw, H / sh);
    if (fit === 'blur' && Math.abs(sw / sh - W / H) > 0.01) {
      sg.filter = 'blur(3px)'; sg.drawImage(src, (small.width - sw * cover / 12) / 2, (small.height - sh * cover / 12) / 2, sw * cover / 12, sh * cover / 12); sg.filter = 'none';
      g.filter = filter + ' brightness(.7)'; g.drawImage(small, -W * 0.05, -H * 0.05, W * 1.1, H * 1.1);
      const k = contain * z, w = sw * k, h = sh * k;
      g.filter = filter; g.drawImage(src, (W - w) / 2 + px * W, (H - h) / 2 + py * H, w, h); g.filter = 'none';
    } else {
      const k = cover * z, w = sw * k, h = sh * k;
      g.filter = filter; g.drawImage(src, (W - w) / 2 + px * W, (H - h) / 2 + py * H, w, h); g.filter = 'none';
    }
  };
}
/** Ken Burns for photo i at progress q (0..1): alternates zoom-in / zoom-out with a gentle pan. */
const kenBurns = (i, q) => { const zin = i % 2 === 0, z = zin ? 1 + 0.12 * q : 1.12 - 0.12 * q, dir = i % 4 < 2 ? 1 : -1; return { z, px: dir * 0.015 * (q - 0.5), py: 0 }; };

function compose(ctx, W, H, A, B, p, type) {
  const draw = (c, x = 0, y = 0, alpha = 1) => { if (!c) return; ctx.globalAlpha = alpha; ctx.drawImage(c, x, y); ctx.globalAlpha = 1; };
  ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
  if (!B) return draw(A);
  const e = ease(p);
  if (type === 'fade') { draw(A); draw(B, 0, 0, p); }
  else if (type === 'dip') { if (p < 0.5) draw(A, 0, 0, 1 - 2 * p); else draw(B, 0, 0, 2 * p - 1); }
  else if (type === 'flash') { draw(p < 0.5 ? A : B); ctx.fillStyle = `rgba(255,255,255,${1 - Math.abs(2 * p - 1)})`; ctx.fillRect(0, 0, W, H); }
  else if (type === 'slide') { draw(A, -W * e * 0.3); draw(B, W * (1 - e)); }
  else if (type === 'push') { draw(A, -W * e); draw(B, W * (1 - e)); }
  else if (type === 'up') { draw(A, 0, -H * e * 0.3); draw(B, 0, H * (1 - e)); }
  else if (type === 'wipe') { draw(A); ctx.save(); ctx.beginPath(); ctx.rect(W * (1 - p), 0, W * p, H); ctx.clip(); draw(B); ctx.restore(); } // reveals from the right: natural for RTL
  else if (type === 'circle') { draw(A); ctx.save(); ctx.beginPath(); ctx.arc(W / 2, H / 2, Math.hypot(W, H) / 2 * e, 0, Math.PI * 2); ctx.clip(); draw(B); ctx.restore(); }
  else if (type === 'zoom') {   // zoom through: A grows and fades, B settles from slightly larger (never smaller than the frame: no edges)
    const z = (c, k, a) => { ctx.save(); ctx.translate(W / 2, H / 2); ctx.scale(k, k); ctx.translate(-W / 2, -H / 2); draw(c, 0, 0, a); ctx.restore(); };
    z(A, 1 + 0.3 * e, 1); z(B, 1.2 - 0.2 * e, p);
  }
  else if (type === 'blur') { const b = Math.round(Math.sin(p * Math.PI) * 18); ctx.filter = `blur(${b}px)`; draw(A, 0, 0, 1); draw(B, 0, 0, p); ctx.filter = 'none'; }
  else draw(p < 0.5 ? A : B);
}

/** Shared frame source for render() and frameAt(): canvas of clip i at output time t, fully painted. */
function frames(clips, S, W, H, o) {
  const f = filterCss(o.filter), paint = painter(W, H, o.fit || 'crop', f);
  const sinks = clips.map((c) => {
    if (c.info.kind === 'image') return null;
    if ((o.fit || 'crop') === 'crop') return new CanvasSink(c.info.v, { width: W, height: H, fit: 'cover' });
    const k = Math.min(W / c.info.width, H / c.info.height, 1.5), ev = (x) => Math.max(2, Math.round(x / 2) * 2);
    return new CanvasSink(c.info.v, { width: ev(c.info.width * k), height: ev(c.info.height * k), fit: 'fill' });
  });
  const rd = new Array(clips.length).fill(null), slots = [new OffscreenCanvas(W, H), new OffscreenCanvas(W, H)];
  return {
    async get(i, t, slot, random) {
      const c = clips[i], g = slots[slot].getContext('2d'), q = Math.min(1, Math.max(0, (t - S[i]) / len(c)));
      if (c.info.kind === 'image') { paint(g, c.info.bmp, c.info.width, c.info.height, c.kb === false ? null : kenBurns(i, q)); return slots[slot]; }
      const src = c.trim[0] + (t - S[i]) * (c.speed || 1);
      let cv;
      if (random) cv = (await sinks[i].getCanvas(Math.min(src, c.info.duration - 0.03)))?.canvas;
      else { if (!rd[i]) rd[i] = reader(sinks[i], c.trim[0], c.trim[1]); cv = await rd[i].at(src); }
      paint(g, cv, cv ? cv.width : 2, cv ? cv.height : 2, null);
      return slots[slot];
    },
    release(before) { for (let i = 0; i < before; i++) if (rd[i]) { rd[i].close(); rd[i] = null; } },
    close() { rd.forEach((r) => r?.close()); },
  };
}

/** One still frame of the output at time t (cover picker): no transition blend, with an optional title on top. */
export async function frameAt(o, t, title) {
  const clips = o.clips, { S, total } = plan(clips);
  const [W, H] = outSize(clips[0].info.width, clips[0].info.height, o.aspect);
  t = Math.min(Math.max(0, t), Math.max(0, total - 0.05));
  let i = 0; for (let k = 0; k < clips.length; k++) if (t >= S[k]) i = k;
  const fr = frames(clips, S, W, H, o);
  const cv = new OffscreenCanvas(W, H), ctx = cv.getContext('2d');
  await document.fonts?.load('800 40px Vazirmatn', 'سلام');
  ctx.drawImage(await fr.get(i, t, 0, true), 0, 0);
  fr.close();
  if (title && title.text.trim()) drawLayers(ctx, W, H, [{ type: 'text', s: 0, e: 1, anim: 'none', x: 0.5, y: title.y ?? 0.5, size: title.size ?? 0.3, text: title.text, color: title.color || '#fff', style: title.style || 'box', bg: title.bg || '#000', weight: 900 }], 0.5);
  return cv.convertToBlob({ type: 'image/jpeg', quality: 0.92 });
}

/** Linear-interpolating sample at source time ts (s) from buffer that starts at b0 (s). */
const sample = (ch, bs, b0, ts) => { const pos = (ts - b0) * bs, j = Math.max(0, Math.min(ch.length - 1, Math.floor(pos))), j2 = Math.min(j + 1, ch.length - 1), fr = pos - Math.floor(pos); return ch[j] * (1 - fr) + ch[j2] * fr; };

/** Mix every clip's own sound onto the output timeline (speed, trims, cross-fades over overlaps) into L/R at rate SR. */
async function mixOrig(clips, d, S, SR, vol, L, R, stop = () => {}) {
  const n = clips.length, total_n = L.length;
  for (let i = 0; i < n; i++) {
    const c = clips[i], sp = c.speed || 1;
    if (!c.info.hasAudio) continue;
    const fin = i > 0 && d[i - 1] > 0 ? d[i - 1] : 0, fout = i < n - 1 && d[i] > 0 ? d[i] : 0, end = S[i] + len(c);
    for await (const { buffer, timestamp } of new AudioBufferSink(c.info.a).buffers(c.trim[0], c.trim[1])) {
      stop();
      const bs = buffer.sampleRate, c0 = buffer.getChannelData(0), c1 = buffer.numberOfChannels > 1 ? buffer.getChannelData(1) : c0;
      const g0 = S[i] + (timestamp - c.trim[0]) / sp, g1 = g0 + buffer.length / bs / sp;   // this buffer on the output timeline
      const from = Math.max(Math.ceil(g0 * SR), Math.ceil(S[i] * SR)), to = Math.min(Math.floor(g1 * SR), Math.floor(end * SR), total_n);
      for (let di = from; di < to; di++) {
        const tl = di / SR, ts = c.trim[0] + (tl - S[i]) * sp;
        const g = vol * (fin ? Math.min(1, (tl - S[i]) / fin) : 1) * (fout ? Math.min(1, (end - tl) / fout) : 1);
        L[di] += sample(c0, bs, timestamp, ts) * g; R[di] += sample(c1, bs, timestamp, ts) * g;
      }
    }
  }
}

/** The voice track of the whole edit as a 16 kHz mono 16-bit WAV (what speech recognisers expect). Times match the output timeline. */
export async function speechWav(o) {
  const clips = o.clips, { d, S, total } = plan(clips), sr = 16000;
  if (!clips.some((c) => c.info.hasAudio)) throw new Error('no-audio');
  const n = Math.ceil(total * sr), L = new Float32Array(n), R = new Float32Array(n);
  await mixOrig(clips, d, S, sr, 1, L, R, () => { if (o.signal?.aborted) throw new DOMException('cancelled', 'AbortError'); });
  const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const str = (off, x) => { for (let i = 0; i < x.length; i++) v.setUint8(off + i, x.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, 36 + n * 2, true); str(8, 'WAVE'); str(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) { const x = Math.max(-1, Math.min(1, (L[i] + R[i]) / 2)); v.setInt16(44 + i * 2, x < 0 ? x * 0x8000 : x * 0x7fff, true); }
  return new Blob([buf], { type: 'audio/wav' });
}

/** Music ducking + loudness: pure functions on Float32 L/R, exported for tests. */
export function duckGains(L, R, sr, { win = 0.05, attack = 0.08, release = 0.45, floor = 0.3 } = {}) {
  const n = Math.max(1, Math.round(sr * win)), m = Math.ceil(L.length / n), db = new Float32Array(m);
  for (let w = 0; w < m; w++) { let s = 0; const a = w * n, b = Math.min(L.length, a + n); for (let i = a; i < b; i++) s += (L[i] * L[i] + R[i] * R[i]) / 2; db[w] = 10 * Math.log10(s / Math.max(1, b - a) + 1e-10); }
  const sorted = [...db].sort((a, b) => a - b), thr = Math.max(-45, sorted[Math.floor(m * 0.2)] + 12);
  const g = new Float32Array(m); let cur = 1;
  for (let w = 0; w < m; w++) { const want = db[w] > thr ? floor : 1, k = want < cur ? win / attack : win / release; cur += (want - cur) * Math.min(1, k); g[w] = cur; }
  return { g, n };
}
export function normalize(L, R, target = 0.12) {
  let s = 0, cnt = 0;
  for (let i = 0; i < L.length; i += 4) { const v = (Math.abs(L[i]) + Math.abs(R[i])) / 2; if (v > 0.003) { s += v * v; cnt++; } }
  if (!cnt) return 1;
  const k = Math.min(4, Math.max(0.5, target / Math.sqrt(s / cnt)));
  const lim = (x) => { x *= k; const a = Math.abs(x); return a <= 0.85 ? x : Math.sign(x) * (0.85 + 0.15 * Math.tanh((a - 0.85) / 0.15)); };
  for (let i = 0; i < L.length; i++) { L[i] = lim(L[i]); R[i] = lim(R[i]); }
  return k;
}

/** o: {clips:[{info,trim:[s,e],speed,tr:{type,dur}}], aspect, fit, filter, subs, subStyle, layers, music:File|null, musicVol, origVol, duck, loud, scale?, onProgress, signal} -> Blob (mp4). Times are output-timeline seconds. */
export async function render(o) {
  const clips = o.clips, n = clips.length;
  if (!n) throw new Error('no-clips');
  const { d, S, total } = plan(clips);
  if (total > MAX_TOTAL + 0.01) throw new Error('too-long');
  let [W, H] = outSize(clips[0].info.width, clips[0].info.height, o.aspect);
  if (o.scale && o.scale < 1) { const ev = (x) => Math.max(2, Math.round(x * o.scale / 2) * 2); W = ev(W); H = ev(H); }
  const useOrig = o.origVol > 0 && clips.some((c) => c.info.hasAudio), useMusic = !!o.music;
  const codec = await getFirstEncodableVideoCodec(['avc', 'vp9', 'av1'], { width: W, height: H });
  if (!codec) throw new Error('no-encoder');
  if (useOrig || useMusic) await ensureAac();

  const target = new BufferTarget();
  const out = new Output({ format: new Mp4OutputFormat({ fastStart: 'in-memory' }), target });
  const cv = new OffscreenCanvas(W, H), ctx = cv.getContext('2d');
  const vSrc = new CanvasSource(cv, { codec, bitrate: o.scale && o.scale < 1 ? 1_500_000 : QUALITY_HIGH });
  out.addVideoTrack(vSrc);
  const aSrc = (useOrig || useMusic) ? new AudioBufferSource({ codec: 'aac', bitrate: 128000 }) : null;
  if (aSrc) out.addAudioTrack(aSrc);
  await out.start();
  const stop = () => { if (o.signal?.aborted) throw new DOMException('cancelled', 'AbortError'); };
  const prog = (p) => o.onProgress?.(Math.min(1, p));
  const fr = frames(clips, S, W, H, o), layers = o.layers || [];

  try {
    await document.fonts?.load('800 40px Vazirmatn', 'سلام');
    const N = Math.max(1, Math.round(total * FPS));
    for (let k = 0; k < N; k++) {
      stop();
      const t = Math.min(k / FPS, total - 0.001);
      const act = [];
      for (let i = 0; i < n; i++) if (t >= S[i] - 1e-6 && t < S[i] + len(clips[i])) act.push(i);
      if (!act.length) act.push(n - 1);
      fr.release(act[0]);
      const A = await fr.get(act[0], t, 0);
      let B = null, p = 0;
      if (act.length > 1) { B = await fr.get(act[1], t, 1); p = Math.min(1, Math.max(0, (t - S[act[1]]) / d[act[0]])); }
      compose(ctx, W, H, A, B, p, clips[act[0]].tr?.type);
      drawFx(ctx, W, H, t, o.fx);
      drawLayers(ctx, W, H, layers, t);
      drawSubs(ctx, W, H, o.subs, t, o.subStyle);
      await vSrc.add(k / FPS, 1 / FPS);
      prog((k / N) * (aSrc ? 0.8 : 0.98));
    }
    fr.close();
    vSrc.close();

    if (aSrc) {
      const total_n = Math.ceil(total * SR), L = new Float32Array(total_n), R = new Float32Array(total_n);
      if (useOrig) await mixOrig(clips, d, S, SR, o.origVol, L, R, stop);

      if (useMusic) {
        const m = await new OfflineAudioContext(2, 1, SR).decodeAudioData(await o.music.arrayBuffer());
        const m0 = m.getChannelData(0), m1 = m.numberOfChannels > 1 ? m.getChannelData(1) : m0;
        const dk = (o.duck && useOrig) ? duckGains(L, R, SR) : null;   // music steps back while someone speaks
        for (let di = 0; di < total_n; di++) {
          const g = o.musicVol * Math.min(1, Math.max(0, (total - di / SR) / 1.5)) * (dk ? dk.g[Math.floor(di / dk.n)] : 1);
          L[di] += m0[di % m0.length] * g; R[di] += m1[di % m1.length] * g;
        }
      }
      if (o.loud) normalize(L, R);
      for (let s = 0; s < total_n; s += SR) {
        stop();
        const cnt = Math.min(SR, total_n - s), ab = new AudioBuffer({ length: cnt, sampleRate: SR, numberOfChannels: 2 });
        const l = L.subarray(s, s + cnt), r = R.subarray(s, s + cnt);
        for (let q = 0; q < cnt; q++) { l[q] = l[q] > 1 ? 1 : l[q] < -1 ? -1 : l[q]; r[q] = r[q] > 1 ? 1 : r[q] < -1 ? -1 : r[q]; }
        ab.copyToChannel(l, 0); ab.copyToChannel(r, 1);
        await aSrc.add(ab);
        prog(0.8 + 0.19 * (s / total_n));
      }
      aSrc.close();
    }
    prog(0.99);
    await out.finalize();
  } catch (e) {
    fr.close();
    await out.cancel().catch(() => {});
    throw e;
  }
  return new Blob([target.buffer], { type: 'video/mp4' });
}
