import { probe, probeImage, render, supported, outSize, drawSubs, drawFx, drawLayers, drawSafe, plan, len, thumb, speechParts, speechWav, frameAt, parseMarks, plainSub, TRANS, ANIMS, SPEEDS, MAX_TOTAL } from './engine.js';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const FA = '۰۱۲۳۴۵۶۷۸۹';
const fa = (v) => String(v).replace(/\d/g, (d) => FA[d]);
const fmt = (t) => { t = Math.max(0, t); const m = Math.floor(t / 60), s = (t % 60).toFixed(1).padStart(4, '0'); return fa(`${m}:${s}`); };
const MAX_IN = 700 * 1048576, MAX_IMG = 30 * 1048576;
const EMOJI = '🔥 ❤️ 😍 😂 👏 🎉 ✨ ⭐ 💯 ✅ 👇 👉 📌 🎁 🛍️ 💸 🏷️ ⚡ 🚀 📣 💬 📞 📍 🕒 🆕 ☕ 🌸 🍉 🎂 🌙'.split(' ');

const LOOKS = {
  none: { b: 1, c: 1, s: 1, g: 0, sep: 0 }, warm: { b: 1.04, c: 1.05, s: 1.15, g: 0, sep: 0.18 },
  cool: { b: 1, c: 1.06, s: 0.95, g: 0, sep: 0 }, cine: { b: 0.96, c: 1.18, s: 0.88, g: 0, sep: 0.08 },
  bw: { b: 1, c: 1.12, s: 1, g: 1, sep: 0 }, vivid: { b: 1.03, c: 1.12, s: 1.35, g: 0, sep: 0 }, fade: { b: 1.08, c: 0.86, s: 0.8, g: 0, sep: 0.1 },
};
const st = { clips: [], sel: 0, aspect: 'orig', fit: 'crop', safe: false, look: { ...LOOKS.none }, subs: [], sub: { size: 5.2, pos: 'bottom', color: '#ffffff', bg: true, style: 'classic', brand: '#c8282d', align: 'right' }, fx: { shade: false, dust: false },
  layers: [], lsel: -1, music: null, musicVol: 0.35, origVol: 1, duck: true, loud: true, abort: null, result: null, cover: null };

const vid = $('#vid'), pimg = $('#pimg'), cv = $('#ov'), ctx = cv.getContext('2d'), bg = $('#bgc'), bgx = bg.getContext('2d'), stage = $('#stage'), mus = new Audio();

$('#speed').innerHTML = SPEEDS.map((v) => `<option value="${v}">${fa(v)}×</option>`).join('');
if (!supported()) { $('#unsupported').hidden = false; $('#drop').hidden = true; }

/* ---------- clips ---------- */
const cur = () => st.clips[st.sel];
const offset = () => plan(st.clips).S[st.sel] || 0;  // where the selected clip starts on the output timeline
const isImg = (c) => c && c.info.kind === 'image';
/** Output-timeline time of what the preview shows now. */
const nowT = () => { const c = cur(); if (!c) return 0; return isImg(c) ? offset() + (st.imgT || 0) : offset() + (vid.currentTime - c.trim[0]) / (c.speed || 1); };
const clone = (c, trim) => ({ ...c, trim, tr: { ...c.tr }, thumb: c.thumb });
async function addClip(file) {
  if (!file) return;
  const image = /^image\//.test(file.type) || /\.(jpe?g|png|webp)$/i.test(file.name);
  if (file.size > (image ? MAX_IMG : MAX_IN)) return msg(image ? 'حجم عکس حداکثر ۳۰ مگابایت است' : `حجم ویدیو بیشتر از ${fa(700)} مگابایت است؛ ابتدا آن را کوتاه کنید`, true);
  msg(image ? 'در حال خواندن عکس…' : 'در حال خواندن ویدیو…');
  try {
    const info = image ? await probeImage(file) : await probe(file);
    const c = { file, info, url: URL.createObjectURL(file), trim: [0, image ? 3 : Math.round(info.duration * 10) / 10], speed: 1, tr: { type: 'fade', dur: 0.6 }, thumb: '' };
    if (plan([...st.clips, c]).total > MAX_TOTAL) { URL.revokeObjectURL(c.url); return msg(`مجموع طول ویدیو حداکثر ${fa(MAX_TOTAL / 60)} دقیقه است`, true); }
    st.clips.push(c);
    thumb(info, 0.5).then((u) => { c.thumb = u; strip(); }).catch(() => {});
    $('#drop').hidden = true; $('#work').hidden = false;
    select(st.clips.length - 1);
    msg('');
  } catch (e) { msg(e.message === 'no-video' ? 'ویدیو در این فایل پیدا نشد' : image ? 'این عکس خوانده نشد (jpg، png، webp)' : 'این فرمت پشتیبانی نمی‌شود (mp4، mov، webm)', true); }
}
function select(i) {
  st.sel = Math.min(Math.max(0, i), st.clips.length - 1);
  const c = cur(), img = isImg(c);
  vid.hidden = img; pimg.hidden = !img; st.imgT = 0;
  if (img) { vid.pause(); vid.removeAttribute('src'); pimg.src = c.url; } else { vid.src = c.url; vid.load(); vid.playbackRate = c.speed || 1; }
  $('#meta').textContent = img ? `عکس ${fa(c.info.width)}×${fa(c.info.height)}` : `${fa(c.info.width)}×${fa(c.info.height)} · ${fmt(c.info.duration)}${c.info.hasAudio ? '' : ' · بدون صدا'}`;
  $('#vtrim').hidden = img; $('#itrim').hidden = !img;
  if (!img) $('#ts').max = $('#te').max = c.info.duration;
  $('#speed').value = String(c.speed || 1); $('#speedRow').hidden = img;
  $('#silence').hidden = img || !c.info.hasAudio; $('#split').hidden = img;
  $('#kb').checked = c.kb !== false;
  $('#oaudio').disabled = !st.clips.some((x) => x.info.hasAudio);
  layout(); trimUI(); strip();
}
function strip() {
  const box = $('#strip'); box.textContent = '';
  const { d, total } = plan(st.clips), last = st.clips.length - 1;
  st.clips.forEach((c, i) => {
    const el = document.createElement('div'); el.className = 'clip' + (i === st.sel ? ' on' : '');
    el.innerHTML = '<button type="button" class="pick" aria-label="انتخاب"><img alt="" hidden><b class="num"></b><small></small></button><div class="ops"><button type="button" class="btn sm ghost" data-a="l" aria-label="یک جا به قبل" title="یک جا به قبل">→</button><button type="button" class="btn sm ghost" data-a="r" aria-label="یک جا به بعد" title="یک جا به بعد">←</button><button type="button" class="btn sm ghost danger" data-a="x" aria-label="حذف کلیپ" title="حذف کلیپ">✕</button></div>';
    const im = $('img', el); if (c.thumb) { im.src = c.thumb; im.hidden = false; }
    $('b', el).textContent = fa(i + 1) + (isImg(c) ? ' 🖼' : '') + ((c.speed || 1) !== 1 ? ' ' + fa(c.speed) + '×' : '');
    $('small', el).textContent = fmt(len(c));
    $('.pick', el).onclick = () => select(i);
    $('[data-a=l]', el).disabled = i === 0; $('[data-a=r]', el).disabled = i === last;
    $$('.ops button', el).forEach((b) => b.onclick = () => {
      const a = b.dataset.a;
      if (a === 'x') { if (!st.clips.some((x, j) => j !== i && x.url === c.url)) URL.revokeObjectURL(c.url); st.clips.splice(i, 1); if (!st.clips.length) return location.reload(); st.sel = Math.min(st.sel, st.clips.length - 1); select(st.sel); }
      else { const j = a === 'l' ? i - 1 : i + 1; if (j < 0 || j > last) return; [st.clips[i], st.clips[j]] = [st.clips[j], st.clips[i]]; select(st.sel === i ? j : st.sel === j ? i : st.sel); }
    });
    box.append(el);
    if (i < last) {
      const t = document.createElement('label'); t.className = 'tr';
      t.innerHTML = '<span>انتقال</span><select aria-label="نوع انتقال">' + Object.entries(TRANS).map(([k, l]) => `<option value="${k}"${c.tr.type === k ? ' selected' : ''}>${l}</option>`).join('') + '</select>';
      $('select', t).onchange = (ev) => { c.tr.type = ev.target.value; strip(); };
      if (c.tr.type !== 'none') {
        const r = document.createElement('input'); r.type = 'range'; r.min = 0.2; r.max = 2; r.step = 0.1; r.value = c.tr.dur; r.setAttribute('aria-label', 'مدت انتقال');
        r.oninput = (ev) => { c.tr.dur = +ev.target.value; $('small', t).textContent = fa(c.tr.dur.toFixed(1)) + ' ثانیه'; }; r.onchange = strip;
        const sm = document.createElement('small'); sm.textContent = fa(d[i].toFixed(1)) + ' ثانیه'; t.append(r, sm);
      }
      box.append(t);
    }
  });
  $('#ccount').textContent = fa(st.clips.length); $('#tdur').textContent = fmt(total);
  $('#total').textContent = fmt(total);
}
function msg(t, err) { const m = $('#msg'); m.textContent = t; m.className = 'help' + (err ? ' err' : ''); m.hidden = !t; }

/* ---------- stage / preview ---------- */
function layout() {
  const [W, H] = outSize(st.clips[0].info.width, st.clips[0].info.height, st.aspect);
  stage.style.aspectRatio = `${W} / ${H}`;
  cv.width = Math.round(W / 2); cv.height = Math.round(H / 2);
  const f = lookCss();
  vid.style.filter = pimg.style.filter = f;
  vid.style.objectFit = pimg.style.objectFit = st.fit === 'blur' ? 'contain' : 'cover';
  bg.hidden = st.fit !== 'blur'; stage.classList.toggle('blurfit', st.fit === 'blur'); bg.style.filter = `${f} blur(14px) brightness(.7)`;
  frame();
}
const lookCss = () => { const l = st.look; return `brightness(${l.b}) contrast(${l.c}) saturate(${l.s}) grayscale(${l.g}) sepia(${l.sep})`; };
let queued = false;
function frame() {
  if (queued) return; queued = true;
  requestAnimationFrame(draw);
}
function draw() {
  queued = false;
  const c = cur();
  ctx.clearRect(0, 0, cv.width, cv.height);
  if (c && st.fit === 'blur') { const src = isImg(c) ? pimg : vid; bg.width = 48; bg.height = Math.round(48 * cv.height / cv.width); try { const sw = src.videoWidth || src.naturalWidth, sh = src.videoHeight || src.naturalHeight, k = Math.max(bg.width / sw, bg.height / sh); if (sw) bgx.drawImage(src, (bg.width - sw * k) / 2, (bg.height - sh * k) / 2, sw * k, sh * k); } catch { /* not ready */ } }
  const t = nowT();
  drawFx(ctx, cv.width, cv.height, t, st.fx);
  drawLayers(ctx, cv.width, cv.height, st.layers, t, isImg(c) || vid.paused);
  drawSubs(ctx, cv.width, cv.height, st.subs, t, st.sub);
  if (st.lsel >= 0 && st.layers[st.lsel]?._box) { const b = st.layers[st.lsel]._box; ctx.save(); ctx.strokeStyle = '#38bdf8'; ctx.setLineDash([5, 4]); ctx.lineWidth = 2; ctx.strokeRect(b[0] - 3, b[1] - 3, b[2] + 6, b[3] + 6); ctx.restore(); }
  if (st.safe) drawSafe(ctx, cv.width, cv.height);
  if (c && !isImg(c)) { const [a, b] = c.trim; if (!vid.paused && vid.currentTime >= b) { vid.pause(); vid.currentTime = a; } }
  $('#now').textContent = fmt(t);
  if (c && !isImg(c) && !vid.paused && !document.hidden) frame();   // only animate while playing
}
['play', 'seeked', 'timeupdate', 'loadeddata'].forEach((ev) => vid.addEventListener(ev, frame));
pimg.addEventListener('load', frame);
vid.addEventListener('play', () => { const t = cur().trim; if (vid.currentTime < t[0] || vid.currentTime >= t[1]) vid.currentTime = t[0]; vid.playbackRate = cur().speed || 1; syncMusic(true); });
vid.addEventListener('pause', () => mus.pause());
vid.addEventListener('seeked', () => syncMusic(!vid.paused));
function syncMusic(play) {
  if (!st.music) return;
  mus.volume = st.musicVol; vid.volume = st.origVol;
  mus.currentTime = Math.max(0, nowT()) % (mus.duration || 1e9);
  if (play) mus.play().catch(() => {});
}
$$('[name=fit]').forEach((r) => r.onchange = () => { st.fit = r.value; layout(); });
$('#safe').onchange = (e) => { st.safe = e.target.checked; frame(); };

/* ---------- trim / speed / split / silence (selected clip) ---------- */
function trimUI() {
  const c = cur(); if (!c) return;
  if (isImg(c)) { $('#idur').value = c.trim[1]; $('#iduv').textContent = fa(c.trim[1].toFixed(1)) + ' ثانیه'; return; }
  const [a, b] = c.trim; $('#ts').value = a; $('#te').value = b;
  $('#tsv').textContent = fmt(a); $('#tev').textContent = fmt(b);
}
function setTrim(a, b) {
  const c = cur(), dur = c.info.duration;
  a = Math.min(Math.max(0, a), dur); b = Math.min(Math.max(0, b), dur);
  if (b - a < 0.5) { if (document.activeElement?.id === 'ts') a = Math.max(0, b - 0.5); else b = Math.min(dur, a + 0.5); }
  const old = c.trim; c.trim = [a, b];
  if (plan(st.clips).total > MAX_TOTAL) { c.trim = old; msg(`مجموع طول ویدیو حداکثر ${fa(MAX_TOTAL / 60)} دقیقه است`, true); }
  trimUI(); strip();
}
$('#ts').oninput = (e) => { setTrim(+e.target.value, cur().trim[1]); vid.currentTime = cur().trim[0]; };
$('#te').oninput = (e) => { setTrim(cur().trim[0], +e.target.value); vid.currentTime = Math.max(0, cur().trim[1] - 0.1); };
$('#tsHere').onclick = () => setTrim(vid.currentTime, cur().trim[1]);
$('#teHere').onclick = () => setTrim(cur().trim[0], vid.currentTime);
$('#idur').oninput = (e) => { cur().trim = [0, +e.target.value]; trimUI(); strip(); };
$('#kb').onchange = (e) => { cur().kb = e.target.checked; };
$('#speed').onchange = (e) => {
  const c = cur(), old = c.speed; c.speed = +e.target.value;
  if (plan(st.clips).total > MAX_TOTAL) { c.speed = old; e.target.value = String(old); return msg(`مجموع طول ویدیو حداکثر ${fa(MAX_TOTAL / 60)} دقیقه است`, true); }
  vid.playbackRate = c.speed; strip(); frame();
};
$('#split').onclick = () => {
  const c = cur(), t = vid.currentTime;
  if (t - c.trim[0] < 0.3 || c.trim[1] - t < 0.3) return msg('برای برش، نشانگر را جایی وسط کلیپ ببرید', true);
  const b = clone(c, [t, c.trim[1]]); c.trim = [c.trim[0], t]; c.tr = { type: 'none', dur: 0.6 };
  st.clips.splice(st.sel + 1, 0, b); strip(); msg('کلیپ در همین لحظه دو تکه شد');
};
$('#silence').onclick = async () => {
  const c = cur(), btn = $('#silence'); btn.disabled = true; msg('در حال پیدا کردن مکث‌ها…');
  try {
    const parts = await speechParts(c.info, c.trim);
    if (parts.length <= 1 && Math.abs(parts[0][0] - c.trim[0]) < 0.05 && Math.abs(parts[0][1] - c.trim[1]) < 0.05) return msg('مکث قابل حذفی پیدا نشد');
    const before = len(c), tr = c.tr, pieces = parts.map((p, k) => ({ ...clone(c, p), tr: k < parts.length - 1 ? { type: 'none', dur: 0.6 } : { ...tr } }));
    st.clips.splice(st.sel, 1, ...pieces);
    const after = pieces.reduce((s, x) => s + len(x), 0);
    select(st.sel); msg(`${fa(parts.length)} تکه ماند؛ ${fa((before - after).toFixed(1))} ثانیه مکث حذف شد`);
  } catch { msg('بررسی صدا ممکن نشد', true); } finally { btn.disabled = false; }
};
$('#addclip').onchange = async (e) => { const fs = [...e.target.files]; e.target.value = ''; for (const f of fs) await addClip(f); };

/* ---------- look / aspect ---------- */
$$('[name=aspect]').forEach((r) => r.onchange = () => { st.aspect = r.value; layout(); });
$$('[name=look]').forEach((r) => r.onchange = () => { st.look = { ...LOOKS[r.value] }; ['b', 'c', 's'].forEach((k) => $('#f' + k).value = st.look[k]); layout(); });
['b', 'c', 's'].forEach((k) => $('#f' + k).oninput = (e) => { st.look[k] = +e.target.value; layout(); });

/* ---------- layers: text / sticker / logo ---------- */
function addLayer(l) {
  const t = nowT(), total = plan(st.clips).total;
  st.layers.push({ x: 0.5, y: 0.42, size: 0.3, s: Math.min(t, Math.max(0, total - 1)), e: Math.min(total, t + 3), anim: 'pop', color: '#ffffff', bg: '#7c3aed', style: 'box', weight: 800, ...l });
  st.lsel = st.layers.length - 1; renderLayers(); frame();
}
$('#addText').onclick = () => addLayer({ type: 'text', text: 'متن شما', y: [0.42, 0.3, 0.54][st.layers.filter((l) => l.type === 'text').length % 3] });
$('#emojis').innerHTML = EMOJI.map((e) => `<button type="button" class="emo" aria-label="استیکر ${e}">${e}</button>`).join('');
$$('#emojis .emo').forEach((b) => b.onclick = () => { addLayer({ type: 'emoji', text: b.textContent, size: 0.22, anim: 'pop', y: 0.62, x: 0.5 + ((st.layers.length % 3) - 1) * 0.2 }); $('#emojis').hidden = true; });
$('#addEmoji').onclick = () => { $('#emojis').hidden = !$('#emojis').hidden; };
$('#logo').onchange = async (e) => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  if (f.size > 10 * 1048576) return msg('حجم لوگو حداکثر ۱۰ مگابایت', true);
  try { const bmp = await createImageBitmap(f); const total = plan(st.clips).total; addLayer({ type: 'image', bmp, size: 0.22, x: 0.82, y: 0.1, s: 0, e: total, anim: 'fade', name: f.name }); } catch { msg('این عکس خوانده نشد', true); }
};
function renderLayers() {
  const box = $('#layers'); box.textContent = '';
  const total = plan(st.clips).total;
  st.layers.forEach((l, i) => {
    const r = document.createElement('div'); r.className = 'layer' + (i === st.lsel ? ' on' : '');
    const name = l.type === 'text' ? 'متن' : l.type === 'emoji' ? 'استیکر ' + l.text : 'لوگو';
    r.innerHTML = `<div class="lh"><button type="button" class="btn sm ghost lpick"></button><span class="t2"><bdi class="lt"></bdi></span><button type="button" class="btn sm ghost danger" data-a="x" aria-label="حذف">×</button></div>
      <div class="lb">${l.type === 'text' ? '<textarea rows="2" dir="auto" aria-label="متن"></textarea>' : ''}
      <div class="row3"><label>از <input type="number" class="n ls" step="0.1" min="0"></label><label>تا <input type="number" class="n le" step="0.1" min="0"></label><button type="button" class="btn sm lall">تمام ویدیو</button></div>
      <div class="row3"><label>حرکت <select class="la">${Object.entries(ANIMS).filter(([k]) => k !== 'type' || l.type === 'text').map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select></label><label>اندازه <input type="range" class="lz" min="0.08" max="0.9" step="0.01"></label></div>
      ${l.type === 'text' ? `<div class="row3"><label>سبک <select class="lst"><option value="box">کادر رنگی</option><option value="outline">دورخط</option><option value="shadow">سایه</option><option value="plain">ساده</option></select></label><label class="swatch"><span>متن</span><input type="color" class="lc"></label><label class="swatch"><span>کادر</span><input type="color" class="lbg"></label></div>` : ''}
      ${l.type === 'image' ? '<label class="check"><input type="checkbox" class="lr"> <span>گرد</span></label>' : ''}</div>`;
    $('.lpick', r).textContent = name; $('.lt', r).textContent = l.type === 'text' ? (l.text || '').slice(0, 24) : fmt(l.s) + ' تا ' + fmt(l.e);
    $('.lpick', r).onclick = () => { st.lsel = i === st.lsel ? -1 : i; seekTo(l.s + 0.5); renderLayers(); };
    $('[data-a=x]', r).onclick = () => { st.layers.splice(i, 1); st.lsel = -1; renderLayers(); frame(); };
    const ta = $('textarea', r); if (ta) { ta.value = l.text; ta.oninput = () => { l.text = ta.value; $('.lt', r).textContent = l.text.slice(0, 24); frame(); }; }
    const ls = $('.ls', r), le = $('.le', r); ls.value = l.s.toFixed(1); le.value = l.e.toFixed(1);
    ls.onchange = () => { l.s = Math.min(Math.max(0, +ls.value), l.e - 0.2); renderLayers(); frame(); };
    le.onchange = () => { l.e = Math.min(total, Math.max(l.s + 0.2, +le.value)); renderLayers(); frame(); };
    $('.lall', r).onclick = () => { l.s = 0; l.e = total; renderLayers(); frame(); };
    const la = $('.la', r); la.value = l.anim; la.onchange = () => { l.anim = la.value; seekTo(l.s); frame(); };
    const lz = $('.lz', r); lz.value = l.size; lz.oninput = () => { l.size = +lz.value; frame(); };
    if (l.type === 'text') {
      const s = $('.lst', r), c = $('.lc', r), b = $('.lbg', r); s.value = l.style; c.value = l.color; b.value = l.bg;
      s.onchange = () => { l.style = s.value; frame(); }; c.oninput = () => { l.color = c.value; frame(); }; b.oninput = () => { l.bg = b.value; frame(); };
    }
    const lr = $('.lr', r); if (lr) { lr.checked = !!l.round; lr.onchange = () => { l.round = lr.checked; frame(); }; }
    box.append(r);
  });
  $('#lcount').textContent = fa(st.layers.length);
  stage.classList.toggle('drag', st.lsel >= 0);
}
/** Jump the preview to output time t (selects the clip that shows it). */
function seekTo(t) {
  const P = plan(st.clips); let i = 0; for (let k = 0; k < st.clips.length; k++) if (t >= P.S[k]) i = k;
  if (i !== st.sel) select(i);
  const c = cur(); if (isImg(c)) { st.imgT = Math.max(0, t - P.S[i]); frame(); } else vid.currentTime = c.trim[0] + Math.max(0, t - P.S[i]) * (c.speed || 1);
}
// drag the selected layer on the preview (pointer events only while a layer is selected)
let dragging = null;
cv.addEventListener('pointerdown', (e) => {
  const r = cv.getBoundingClientRect(), x = (e.clientX - r.left) * cv.width / r.width, y = (e.clientY - r.top) * cv.height / r.height;
  const hit = st.layers.map((l, i) => [l, i]).reverse().find(([l]) => l._box && x >= l._box[0] && x <= l._box[0] + l._box[2] && y >= l._box[1] && y <= l._box[1] + l._box[3]);
  if (!hit) { st.lsel = -1; renderLayers(); frame(); return; }
  st.lsel = hit[1]; renderLayers(); dragging = { l: hit[0], dx: hit[0].x - x / cv.width, dy: hit[0].y - y / cv.height }; cv.setPointerCapture(e.pointerId);
});
cv.addEventListener('pointermove', (e) => {
  if (!dragging) return;
  const r = cv.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
  let nx = Math.min(0.98, Math.max(0.02, x + dragging.dx)), ny = Math.min(0.98, Math.max(0.02, y + dragging.dy));
  if (Math.abs(nx - 0.5) < 0.015) nx = 0.5;   // snap to the vertical centre line
  dragging.l.x = nx; dragging.l.y = ny; frame();
});
['pointerup', 'pointercancel'].forEach((ev) => cv.addEventListener(ev, () => { dragging = null; }));

/* ---------- subtitles ---------- */
function renderSubs() {
  st.subs.sort((x, y) => x.s - y.s);
  const box = $('#subs'); box.textContent = '';
  st.subs.forEach((s, i) => {
    const r = document.createElement('div'); r.className = 'subrow';
    r.innerHTML = `<input type="number" step="0.1" min="0" aria-label="شروع" class="n" value="${s.s.toFixed(1)}"><input type="number" step="0.1" min="0" aria-label="پایان" class="n" value="${s.e.toFixed(1)}"><textarea rows="1" aria-label="متن" dir="auto"></textarea><button type="button" class="btn sm ghost danger" aria-label="حذف">×</button>`;
    const [a, b] = $$('input', r), t = $('textarea', r); t.value = s.t;
    a.onchange = () => { s.s = Math.max(0, +a.value); renderSubs(); };
    b.onchange = () => { s.e = Math.max(s.s + 0.2, +b.value); renderSubs(); };
    t.oninput = () => { if (Array.isArray(s.w) && s.w.length !== parseMarks(t.value).toks.length) delete s.w; s.t = t.value; frame(); };   // word times survive edits that keep the word count
    t.onfocus = () => seekTo(s.s);
    $('button', r).onclick = () => { st.subs.splice(i, 1); renderSubs(); };
    box.append(r);
  });
  $('#subcount').textContent = fa(st.subs.length); frame();
}
$('#subAdd').onclick = () => {
  const s = Math.max(0, nowT()); st.subs.push({ s, e: Math.min(plan(st.clips).total, s + 2.5), t: '' }); renderSubs();
  const rows = $$('#subs textarea'); rows[rows.length ? st.subs.findIndex((x) => x.s === s) : 0]?.focus();
};
function parseSrt(txt) {
  const out = [], tm = (x) => { const m = x.trim().match(/(?:(\d+):)?(\d+):(\d+)[.,](\d+)/); return m ? (+(m[1] || 0)) * 3600 + +m[2] * 60 + +m[3] + +m[4].padEnd(3, '0').slice(0, 3) / 1000 : NaN; };
  for (const blk of txt.replace(/\r/g, '').replace(/^\uFEFF/, '').split(/\n\s*\n/)) {
    const l = blk.split('\n').filter((x) => x.trim() !== ''); const i = l.findIndex((x) => x.includes('-->'));
    if (i < 0) continue; const [a, b] = l[i].replace('WEBVTT', '').split('-->').map(tm); const t = l.slice(i + 1).join('\n').replace(/<[^>]+>/g, '');
    if (!isNaN(a) && !isNaN(b) && t) out.push({ s: a, e: b, t });
  }
  return out;
}
$('#srt').onchange = async (e) => {
  const f = e.target.files[0]; if (!f) return; const r = parseSrt(await f.text()); e.target.value = '';
  if (!r.length) return msg('فایل زیرنویس خوانده نشد (srt یا vtt)', true);
  st.subs = r; renderSubs(); msg(`${fa(r.length)} خط زیرنویس اضافه شد`);
};
$('#subClear').onclick = () => { st.subs = []; renderSubs(); };
$('#ssize').oninput = (e) => { st.sub.size = +e.target.value; frame(); };
$$('[name=spos]').forEach((r) => r.onchange = () => { st.sub.pos = r.value; frame(); });
$('#scol').oninput = (e) => { st.sub.color = e.target.value; frame(); };
$('#sbg').onchange = (e) => { st.sub.bg = e.target.checked; frame(); };
function subStyleUI() {
  const kin = st.sub.style !== 'classic';
  $('#kinRow').hidden = !kin; $('#sbgRow').hidden = kin;
  $('#sbrand').value = st.sub.brand;
}
$$('[name=sstyle]').forEach((r) => r.onchange = () => {
  st.sub.style = r.value;
  if (r.value !== 'classic') { st.sub.brand = r.value === 'gold' ? '#f2c14e' : '#c8282d'; if (r.value === 'gold') { st.fx.shade = true; $('#fxShade').checked = true; } }
  subStyleUI(); frame();
});
$('#sbrand').oninput = (e) => { st.sub.brand = e.target.value; frame(); };
$$('[name=salign]').forEach((r) => r.onchange = () => { st.sub.align = r.value; frame(); });
$('#fxShade').onchange = (e) => { st.fx.shade = e.target.checked; frame(); };
$('#fxDust').onchange = (e) => { st.fx.dust = e.target.checked; frame(); };

/* ---------- speech-synced subtitles by this server's Hermes ---------- */
const auto = $('#autosub');
if (auto && $('#subAuto')) {
  const btn = $('#subAuto'), say = (t, busy) => { $('#subMsg').textContent = t; $('#subBar').hidden = !busy; };
  const poll = (id) => fetch(auto.dataset.state.replace('ID', id), { credentials: 'same-origin' }).then((r) => r.json()).then(async (j) => {
    if (j.state === 'waiting' || j.state === 'running') { say(j.state === 'waiting' ? 'در صف هرمس…' : 'هرمس در حال گوش دادن و هم‌زمان‌سازی است…', true); setTimeout(() => poll(id), 5000); return; }
    btn.disabled = false;
    if (j.state !== 'done') return say(j.error || 'ناموفق بود', false);
    const got = await (await fetch(j.src, { credentials: 'same-origin' })).json();
    st.subs = (got.subs || []).filter((x) => x && x.t);
    if (st.sub.style === 'classic') { st.sub.style = 'red'; st.sub.brand = '#c8282d'; const r = $('[name=sstyle][value=red]'); if (r) r.checked = true; subStyleUI(); }
    renderSubs(); say(`${fa(st.subs.length)} خط زیرنویس هم‌زمان با صدا ساخته شد`, false);
  }).catch(() => setTimeout(() => poll(id), 10000));
  btn.onclick = async () => {
    if (!st.clips.length) return say('اول ویدیو را باز کنید', false);
    btn.disabled = true; say('در حال آماده کردن صدای ویدیو…', true);
    try {
      const wav = await speechWav(job(0)), fd = new FormData();
      fd.append('kind', 'subs'); fd.append('prompt', $('#subScript').value.trim()); fd.append('duration', plan(st.clips).total.toFixed(2)); fd.append('audio', wav, 'voice.wav');
      say('در حال ارسال صدا…', true);
      const r = await fetch(auto.dataset.action, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': auto.dataset.csrf }, body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || 'ناموفق بود');
      poll(j.id);
    } catch (e) { btn.disabled = false; say(e.message === 'no-audio' ? 'این ویدیو صدا ندارد' : e.message || 'ناموفق بود', false); }
  };
}
$('#srtOut').onclick = () => {
  const p = (n, w = 2) => String(n).padStart(w, '0'), tc = (t) => { const ms = Math.round(t * 1000); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)},${p(ms % 1000, 3)}`; };
  const txt = st.subs.filter((s) => s.t.trim()).map((s, i) => `${i + 1}\n${tc(s.s)} --> ${tc(s.e)}\n${plainSub(s.t)}\n`).join('\n');
  dl(new Blob(['\uFEFF' + txt], { type: 'text/plain' }), 'subtitles.srt');
};

/* ---------- music ---------- */
$('#music').onchange = (e) => {
  const f = e.target.files[0]; if (!f) return;
  if (f.size > 40 * 1048576) { e.target.value = ''; return msg('فایل موسیقی حداکثر ۴۰ مگابایت', true); }
  st.music = f; mus.src = URL.createObjectURL(f); mus.loop = true; $('#mname').textContent = f.name; $('#mrow').hidden = false;
};
$('#mdel').onclick = () => { st.music = null; mus.pause(); mus.removeAttribute('src'); $('#music').value = ''; $('#mrow').hidden = true; };
$('#mvol').oninput = (e) => { st.musicVol = +e.target.value; mus.volume = st.musicVol; };
$('#oaudio').oninput = (e) => { st.origVol = +e.target.value; vid.volume = st.origVol; };
$('#duck').onchange = (e) => { st.duck = e.target.checked; };
$('#loud').onchange = (e) => { st.loud = e.target.checked; };

/* ---------- cover (reel thumbnail) ---------- */
const job = (scale) => ({ clips: st.clips.map((c) => ({ info: c.info, trim: c.trim, speed: c.speed, kb: c.kb, tr: c.tr })), aspect: st.aspect, fit: st.fit, filter: st.look, subs: st.subs, subStyle: st.sub, fx: st.fx,
  layers: st.layers, music: st.music, musicVol: st.musicVol, origVol: st.origVol, duck: st.duck, loud: st.loud, scale });
$('#coverGo').onclick = async () => {
  const b = $('#coverGo'); b.disabled = true;
  try {
    const blob = await frameAt(job(0), nowT(), { text: $('#ctitle').value, style: $('#cstyle').value, color: $('#ccol').value, bg: $('#cbg').value, y: +$('#cy').value, size: +$('#csize').value });
    if (st.cover) URL.revokeObjectURL(st.cover.url);
    st.cover = { blob, url: URL.createObjectURL(blob) };
    $('#cimg').src = st.cover.url; $('#cout').hidden = false;
  } catch { msg('ساخت کاور ناموفق بود', true); } finally { b.disabled = false; }
};
$('#cdl').onclick = () => st.cover && dl(st.cover.blob, 'cover-' + Date.now() + '.jpg');

/* ---------- export ---------- */
async function build(scale) {
  if (st.abort) return;
  if (st.result) { URL.revokeObjectURL(st.result.url); st.result = null; $('#out').hidden = true; }
  vid.pause(); st.abort = new AbortController();
  $('#go').hidden = $('#quick').hidden = true; $('#cancel').hidden = false; $('#prog').hidden = false; $('#pbar').value = 0; msg(scale ? 'در حال ساخت پیش‌نمایش…' : 'در حال ساخت ویدیو… این صفحه را نبندید');
  try {
    const blob = await render({ ...job(scale), signal: st.abort.signal, onProgress: (p) => { $('#pbar').value = p; $('#pct').textContent = fa(Math.round(p * 100)) + '٪'; } });
    st.result = { blob, url: URL.createObjectURL(blob) };
    $('#outv').src = st.result.url; $('#outsz').textContent = (scale ? 'پیش‌نمایش · ' : '') + fa((blob.size / 1048576).toFixed(1)) + ' مگابایت'; $('#out').hidden = false; msg(scale ? 'پیش‌نمایش آماده است؛ نسخهٔ نهایی با «ساخت ویدیو» ساخته می‌شود' : 'آماده است');
    $('#dl').hidden = $('#use').hidden = !!scale;
    $('#out').scrollIntoView({ behavior: 'smooth', block: 'center' });
  } catch (e) {
    msg(e.name === 'AbortError' ? 'لغو شد' : e.message === 'no-encoder' ? 'این مرورگر نمی‌تواند ویدیو بسازد؛ Chrome یا Edge به‌روز استفاده کنید' : e.message === 'too-long' ? `مجموع طول ویدیو حداکثر ${fa(MAX_TOTAL / 60)} دقیقه است` : 'ساخت ویدیو ناموفق بود: ' + (e.message || ''), true);
  } finally { st.abort = null; $('#go').hidden = $('#quick').hidden = false; $('#cancel').hidden = true; $('#prog').hidden = true; }
}
$('#go').onclick = () => build(0);
$('#quick').onclick = () => build(0.4);
$('#cancel').onclick = () => st.abort?.abort();
function dl(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); }
$('#dl').onclick = () => st.result && dl(st.result.blob, 'studio-' + Date.now() + '.mp4');
$('#use').onclick = async () => {
  if (!st.result) return;
  try { await window.StudioHandoff.put(st.result.blob, st.cover?.blob); location.href = $('#use').dataset.next; } catch { msg('انتقال ناموفق بود؛ فایل را دانلود و در زمان‌بندی انتخاب کنید', true); }
};

/* ---------- AI assistant (server model returns a validated list of edit ops) ---------- */
function applyOps(ops) {
  for (const o of ops) {
    if (o.op === 'aspect') { st.aspect = o.v; const r = $(`[name=aspect][value="${o.v}"]`); if (r) r.checked = true; }
    else if (o.op === 'look') { st.look = { ...LOOKS[o.v] }; const r = $(`[name=look][value="${o.v}"]`); if (r) r.checked = true; }
    else if (o.op === 'adjust') ['b', 'c', 's'].forEach((k) => { if (k in o) st.look[k] = o[k]; });
    else if (o.op === 'sub') st.subs.push({ s: o.s, e: o.e, t: o.t });
    else if (o.op === 'clear_subs') st.subs = [];
    else if (o.op === 'sub_style') { Object.assign(st.sub, o); delete st.sub.op; $('#ssize').value = st.sub.size; $('#scol').value = st.sub.color; $('#sbg').checked = st.sub.bg; const r = $(`[name=spos][value="${st.sub.pos}"]`); if (r) r.checked = true; }
    else if (o.op === 'volume') { if ('orig' in o) { st.origVol = o.orig; $('#oaudio').value = o.orig; vid.volume = o.orig; } if ('music' in o) { st.musicVol = o.music; $('#mvol').value = o.music; mus.volume = o.music; } }
    else if (o.op === 'trim' && st.clips[o.clip] && !isImg(st.clips[o.clip])) { const c = st.clips[o.clip], d = c.info.duration; c.trim = [Math.min(o.s, d), Math.min(o.e, d)]; }
  }
  ['b', 'c', 's'].forEach((k) => $('#f' + k).value = st.look[k]);
  if (plan(st.clips).total > MAX_TOTAL) msg(`مجموع طول ویدیو حداکثر ${fa(MAX_TOTAL / 60)} دقیقه است`, true);
  layout(); trimUI(); strip(); renderSubs();
}
const ai = $('#ai');
if (ai) ai.onsubmit = async (e) => {
  e.preventDefault();
  const q = $('#aiq').value.trim(), b = $('button', ai), out = $('#aimsg');
  if (!q || !st.clips.length) return;
  b.disabled = true; out.textContent = 'در حال فکر کردن…';
  try {
    const r = await fetch(ai.action, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': ai.dataset.csrf },
      body: JSON.stringify({ prompt: q, clips: st.clips.map(len) }) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || 'خطا');
    applyOps(j.ops || []); out.textContent = j.note || 'انجام شد';
  } catch (err) { out.textContent = err.message || 'ناموفق بود'; } finally { b.disabled = false; }
};

/* ---------- drop zone ---------- */
const drop = $('#drop'), pick = $('#pick');
pick.onchange = async () => { for (const f of [...pick.files]) await addClip(f); };
['dragenter', 'dragover'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', async (e) => { for (const f of [...e.dataTransfer.files]) await addClip(f); });
$('#again').onclick = () => { vid.pause(); location.reload(); };
renderSubs(); renderLayers();
if (new URLSearchParams(location.search).get('from') === 'ai' && window.StudioHandoff) {
  window.StudioHandoff.take().then((b) => b && addClip(new File([b], 'ai-video.mp4', { type: 'video/mp4' }))).catch(() => {});
}
window.__studio = st;   // e2e tests read state here
