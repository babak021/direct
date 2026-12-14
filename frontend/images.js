// Studio image maker: posts and stories from templates, text, stickers, shapes and photos. Runs in the browser (Konva), nothing is uploaded.
import Konva from 'konva';

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const FA = '۰۱۲۳۴۵۶۷۸۹';
const fa = (v) => String(v).replace(/\d/g, (d) => FA[d]);
const RTL = /[\u0590-\u08FF]/;
const EMOJI_FONT = '"Noto Color Emoji","Apple Color Emoji","Segoe UI Emoji",sans-serif';
const SIZES = { '1:1': [1080, 1080], '4:5': [1080, 1350], '9:16': [1080, 1920] };
const EMOJI = '🔥 ❤️ 😍 😂 👏 🎉 ✨ ⭐ 💯 ✅ 👇 👉 📌 🎁 🛍️ 💸 🏷️ ⚡ 🚀 📣 💬 📞 📍 🕒 🆕 ☕ 🌸 🍉 🎂 🌙'.split(' ');

const st = { size: '4:5', W: 1080, H: 1350, bg: { kind: 'grad', c1: '#7c3aed', c2: '#db2777', angle: 135, photo: null, b: 0, c: 0, s: 0, blur: 0 }, sel: null, undo: [], redo: [], imgs: new Map(), result: null };
let nid = 1;

/* ---------- stage ---------- */
const host = $('#canvas');
const stage = new Konva.Stage({ container: host, width: 10, height: 10 });
const bgL = new Konva.Layer({ listening: false }), main = new Konva.Layer(), ui = new Konva.Layer();
stage.add(bgL, main, ui);
const tr = new Konva.Transformer({ rotateEnabled: true, keepRatio: true, enabledAnchors: ['top-left', 'top-right', 'bottom-left', 'bottom-right'], anchorSize: 14, borderStroke: '#38bdf8', anchorStroke: '#38bdf8', rotationSnaps: [0, 90, 180, 270], padding: 6 });
const gV = new Konva.Line({ stroke: '#f43f5e', strokeWidth: 2, dash: [8, 6], visible: false }), gH = new Konva.Line({ stroke: '#f43f5e', strokeWidth: 2, dash: [8, 6], visible: false });
ui.add(tr, gV, gH);
let scale = 1;
function fit() {
  const w = Math.max(240, Math.min(host.parentElement.clientWidth - 8, 560)), k = Math.min(w / st.W, (window.innerHeight * 0.72) / st.H);
  scale = k; stage.width(Math.round(st.W * k)); stage.height(Math.round(st.H * k)); stage.scale({ x: k, y: k });
  gV.points([st.W / 2, 0, st.W / 2, st.H]); gH.points([0, st.H / 2, st.W, st.H / 2]);
}
window.addEventListener('resize', () => { fit(); stage.batchDraw(); });

/* ---------- background ---------- */
async function paintBg() {
  bgL.destroyChildren();
  const b = st.bg, W = st.W, H = st.H;
  if (b.kind === 'photo' && b.photo) {
    const img = st.imgs.get(b.photo), k = Math.max(W / img.width, H / img.height);
    const n = new Konva.Image({ image: img, x: (W - img.width * k) / 2, y: (H - img.height * k) / 2, width: img.width * k, height: img.height * k });
    n.cache({ pixelRatio: Math.min(1, 1600 / Math.max(img.width * k, img.height * k)) });
    n.filters([Konva.Filters.Brighten, Konva.Filters.Contrast, Konva.Filters.HSL, Konva.Filters.Blur]);
    n.brightness(b.b); n.contrast(b.c); n.saturation(b.s); n.blurRadius(b.blur);
    bgL.add(n);
    if (b.dim) bgL.add(new Konva.Rect({ width: W, height: H, fill: '#000', opacity: b.dim }));
  } else if (b.kind === 'grad') {
    const a = (b.angle * Math.PI) / 180, dx = Math.cos(a) * W / 2, dy = Math.sin(a) * H / 2;
    bgL.add(new Konva.Rect({ width: W, height: H, fillLinearGradientStartPoint: { x: W / 2 - dx, y: H / 2 - dy }, fillLinearGradientEndPoint: { x: W / 2 + dx, y: H / 2 + dy }, fillLinearGradientColorStops: [0, b.c1, 1, b.c2] }));
  } else bgL.add(new Konva.Rect({ width: W, height: H, fill: b.c1 }));
  bgL.batchDraw();
}

/* ---------- elements (descriptor <-> Konva node) ---------- */
// descriptor: {id, type:'text'|'emoji'|'rect'|'circle'|'star'|'image', x, y, rotation, scale, opacity, ...type props}
function build(d) {
  let n;
  const common = { id: 'n' + d.id, x: d.x, y: d.y, rotation: d.rotation || 0, scaleX: d.scale || 1, scaleY: d.scale || 1, opacity: d.opacity ?? 1, draggable: true };
  if (d.type === 'text') {
    n = new Konva.Label(common);
    const box = d.style === 'box';
    n.add(new Konva.Tag({ fill: box ? d.bg : 'transparent', cornerRadius: d.size * 0.35 }));
    const t = new Konva.Text({ text: d.text, fontFamily: 'Vazirmatn', fontStyle: String(d.weight || 800), fontSize: d.size, fill: d.color, align: d.align || 'center', direction: RTL.test(d.text) ? 'rtl' : 'ltr',
      lineHeight: 1.35, padding: box ? d.size * 0.45 : 4, width: d.width || undefined,
      stroke: d.style === 'outline' ? d.bg : undefined, strokeWidth: d.style === 'outline' ? Math.max(2, d.size * 0.08) : 0, fillAfterStrokeEnabled: true,
      shadowColor: d.style === 'shadow' ? 'rgba(0,0,0,.45)' : undefined, shadowBlur: d.style === 'shadow' ? d.size * 0.18 : 0, shadowOffsetY: d.style === 'shadow' ? d.size * 0.06 : 0 });
    if (!d.width && t.width() > st.W * 0.88) t.width(st.W * 0.88);   // long lines wrap inside the canvas instead of running off it
    n.add(t);
  } else if (d.type === 'emoji') n = new Konva.Text({ ...common, text: d.text, fontSize: d.size, fontFamily: EMOJI_FONT });
  else if (d.type === 'rect') n = new Konva.Rect({ ...common, width: d.w, height: d.h, fill: d.fill, cornerRadius: d.radius || 0, stroke: d.stroke, strokeWidth: d.stroke ? d.sw || 4 : 0, dash: d.dash ? [18, 12] : undefined });
  else if (d.type === 'circle') n = new Konva.Circle({ ...common, radius: d.r, fill: d.fill, stroke: d.stroke, strokeWidth: d.stroke ? d.sw || 4 : 0 });
  else if (d.type === 'star') n = new Konva.Star({ ...common, numPoints: d.points || 12, innerRadius: d.r * 0.82, outerRadius: d.r, fill: d.fill });
  else if (d.type === 'image') {
    const img = st.imgs.get(d.img); if (!img) return null;
    n = new Konva.Image({ ...common, image: img, width: d.w, height: d.h, cornerRadius: d.radius || 0 });
  }
  n.setAttr('desc', d);
  n.on('click tap', () => select(n));
  n.on('dblclick dbltap', () => { select(n); $('#ptext')?.focus(); });
  n.on('dragmove', () => snap(n));
  n.on('dragend transformend', () => { gV.visible(false); gH.visible(false); sync(n); commit(); });
  return n;
}
/** Read position/rotation/scale back from the node into its descriptor. */
function sync(n) { const d = n.getAttr('desc'); Object.assign(d, { x: n.x(), y: n.y(), rotation: n.rotation(), scale: n.scaleX() }); }
const descs = () => main.getChildren().map((n) => { sync(n); return n.getAttr('desc'); });
function centerOf(n) { const r = n.getClientRect({ relativeTo: main }); return [r.x + r.width / 2, r.y + r.height / 2, r]; }
function snap(n) {
  const [cx, cy] = centerOf(n), tol = 14;
  let v = false, h = false;
  if (Math.abs(cx - st.W / 2) < tol) { n.x(n.x() + st.W / 2 - cx); v = true; }
  if (Math.abs(cy - st.H / 2) < tol) { n.y(n.y() + st.H / 2 - cy); h = true; }
  gV.visible(v); gH.visible(h);
}
function add(d, noSelect) {
  d.id = d.id || nid++; nid = Math.max(nid, d.id + 1);
  const n = build(d); if (!n) return null;
  main.add(n);
  if (!noSelect) { select(n); commit(); }
  return n;
}
/** Place a new element centred (descriptor positions are top-left; centre after the first layout). */
function addCentered(d) { const n = add({ x: 0, y: 0, ...d }, true); const [cx, cy] = centerOf(n); n.x(n.x() + st.W / 2 - cx); n.y(n.y() + st.H / 2 - cy); sync(n); select(n); commit(); }

/* ---------- selection + properties ---------- */
function select(n) {
  st.sel = n; tr.nodes(n ? [n] : []);
  const d = n?.getAttr('desc');
  tr.keepRatio(!d || !['rect'].includes(d.type));
  tr.enabledAnchors(d && d.type === 'rect' ? ['top-left', 'top-right', 'bottom-left', 'bottom-right', 'middle-left', 'middle-right', 'top-center', 'bottom-center'] : ['top-left', 'top-right', 'bottom-left', 'bottom-right']);
  props(); ui.batchDraw();
}
stage.on('click tap', (e) => { if (e.target === stage || e.target.getLayer() === bgL) select(null); });
function props() {
  const box = $('#props'), d = st.sel?.getAttr('desc');
  $('#noSel').hidden = !!d; box.hidden = !d;
  $$('[data-for]', box).forEach((el) => { el.hidden = !d || !el.dataset.for.split(' ').includes(d.type); });
  if (!d) return;
  const v = (id, val) => { const el = $('#' + id); if (el && val !== undefined) el.value = val; };
  v('ptext', d.text); v('psize', d.size); v('pweight', String(d.weight || 800)); v('pcolor', d.color); v('pbg', d.bg); v('pstyle', d.style); v('palign', d.align || 'center');
  v('pfill', d.fill); v('pradius', d.radius || 0); v('popacity', d.opacity ?? 1);
}
function rebuild(n) { const d = n.getAttr('desc'), z = n.zIndex(); sync(n); n.destroy(); const m = add(d, true); m.zIndex(z); select(m); return m; }
function setProp(k, val, live) { const n = st.sel; if (!n) return; n.getAttr('desc')[k] = val; const m = rebuild(n); if (!live) commit(); return m; }
let tmo = null;
const later = () => { clearTimeout(tmo); tmo = setTimeout(commit, 500); };
$('#ptext').oninput = (e) => { setProp('text', e.target.value, true); later(); };
$('#psize').oninput = (e) => { setProp('size', +e.target.value, true); later(); };
$('#pweight').onchange = (e) => setProp('weight', +e.target.value);
$('#pcolor').oninput = (e) => { setProp('color', e.target.value, true); later(); };
$('#pbg').oninput = (e) => { setProp('bg', e.target.value, true); later(); };
$('#pstyle').onchange = (e) => setProp('style', e.target.value);
$('#palign').onchange = (e) => setProp('align', e.target.value);
$('#pfill').oninput = (e) => { setProp('fill', e.target.value, true); later(); };
$('#pradius').oninput = (e) => { setProp('radius', +e.target.value, true); later(); };
$('#popacity').oninput = (e) => { const n = st.sel; if (!n) return; n.opacity(+e.target.value); n.getAttr('desc').opacity = +e.target.value; main.batchDraw(); later(); };
$('#pup').onclick = () => { st.sel?.moveUp(); main.batchDraw(); commit(); };
$('#pdown').onclick = () => { st.sel?.moveDown(); main.batchDraw(); commit(); };
$('#pdup').onclick = () => { const n = st.sel; if (!n) return; sync(n); const d = JSON.parse(JSON.stringify(n.getAttr('desc'))); d.id = 0; d.x += 40; d.y += 40; add(d); };
$('#pdel').onclick = () => del();
function del() { if (!st.sel) return; st.sel.destroy(); select(null); commit(); }

/* ---------- history + draft ---------- */
const snapshot = () => JSON.stringify({ size: st.size, bg: st.bg, els: descs() });
function commit() {
  const s = snapshot(); if (st.undo[st.undo.length - 1] === s) return;
  st.undo.push(s); if (st.undo.length > 60) st.undo.shift(); st.redo = [];
  hist(); saveDraft();
}
function restore(s) {
  const o = JSON.parse(s);
  if (o.size !== st.size) setSize(o.size, false);
  st.bg = o.bg; main.destroyChildren(); select(null);
  o.els.forEach((d) => add(d, true)); paintBg(); main.batchDraw(); syncBgUI(); hist(); saveDraft();
}
function hist() { $('#undo').disabled = st.undo.length < 2; $('#redo').disabled = !st.redo.length; }
$('#undo').onclick = () => { if (st.undo.length < 2) return; st.redo.push(st.undo.pop()); restore(st.undo[st.undo.length - 1]); };
$('#redo').onclick = () => { if (!st.redo.length) return; const s = st.redo.pop(); st.undo.push(s); restore(s); };
document.addEventListener('keydown', (e) => {
  if (/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) return;
  if ((e.key === 'Delete' || e.key === 'Backspace') && st.sel) { e.preventDefault(); del(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); $(e.shiftKey ? '#redo' : '#undo').click(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); $('#redo').click(); }
  else if (st.sel && e.key.startsWith('Arrow')) { e.preventDefault(); const k = e.shiftKey ? 20 : 4, n = st.sel; n.x(n.x() + (e.key === 'ArrowLeft' ? -k : e.key === 'ArrowRight' ? k : 0)); n.y(n.y() + (e.key === 'ArrowUp' ? -k : e.key === 'ArrowDown' ? k : 0)); sync(n); later(); }
});
// draft: descriptors + photo blobs in this browser's IndexedDB (same 'studio' database as the video handoff)
const idb = () => new Promise((res, rej) => { const r = indexedDB.open('studio', 1); r.onupgradeneeded = () => r.result.createObjectStore('h'); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
let dtmo = null;
function saveDraft() {
  clearTimeout(dtmo);
  dtmo = setTimeout(async () => {
    try {
      const blobs = {}; for (const [id, img] of st.imgs) if (img._blob) blobs[id] = img._blob;
      const db = await idb(); db.transaction('h', 'readwrite').objectStore('h').put({ s: snapshot(), blobs, nid }, 'imgdraft');
    } catch { /* private mode: no draft */ }
  }, 800);
}
async function loadDraft() {
  try {
    const db = await idb(), r = await new Promise((res) => { const q = db.transaction('h').objectStore('h').get('imgdraft'); q.onsuccess = () => res(q.result); q.onerror = () => res(null); });
    if (!r) return false;
    for (const [id, b] of Object.entries(r.blobs || {})) await loadImg(b, id);
    nid = r.nid || nid; st.undo = [r.s]; restore(r.s); return true;
  } catch { return false; }
}

/* ---------- images ---------- */
async function loadImg(blob, id) {
  const url = URL.createObjectURL(blob), img = new Image();
  await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
  img._blob = blob; id = id || 'i' + Date.now() + Math.random().toString(16).slice(2, 6);
  st.imgs.set(id, img); return id;
}
function readImage(file, cb) {
  if (!file) return;
  if (file.size > 30 * 1048576) return msg('حجم عکس حداکثر ۳۰ مگابایت است', true);
  loadImg(file).then(cb).catch(() => msg('این عکس خوانده نشد', true));
}
$('#addImg').onchange = (e) => { const f = e.target.files[0]; e.target.value = ''; readImage(f, (id) => { const img = st.imgs.get(id), k = Math.min(st.W * 0.6 / img.width, st.H * 0.5 / img.height); addCentered({ type: 'image', img: id, w: img.width * k, h: img.height * k, radius: 24 }); }); };
$('#bgPhoto').onchange = (e) => { const f = e.target.files[0]; e.target.value = ''; readImage(f, (id) => { st.bg = { ...st.bg, kind: 'photo', photo: id }; syncBgUI(); paintBg(); commit(); }); };

/* ---------- add tools ---------- */
const DEF_TEXT = { type: 'text', text: 'متن شما', size: 96, weight: 800, color: '#ffffff', bg: '#111827', style: 'shadow', align: 'center' };
$('#addTitle').onclick = () => addCentered({ ...DEF_TEXT, text: 'عنوان اصلی', size: 120, weight: 900 });
$('#addText').onclick = () => addCentered({ ...DEF_TEXT, size: 64, weight: 700 });
$('#addBadge').onclick = () => addCentered({ ...DEF_TEXT, text: 'ویژه', size: 60, style: 'box', bg: '#e11d48' });
$('#addRect').onclick = () => addCentered({ type: 'rect', w: 640, h: 220, fill: '#ffffff', radius: 32, opacity: 0.9 });
$('#addCircle').onclick = () => addCentered({ type: 'circle', r: 160, fill: '#facc15' });
$('#addStar').onclick = () => addCentered({ type: 'star', r: 170, points: 14, fill: '#f43f5e' });
$('#emojis').innerHTML = EMOJI.map((e) => `<button type="button" class="emo" aria-label="استیکر ${e}">${e}</button>`).join('');
$$('#emojis .emo').forEach((b) => b.onclick = () => { addCentered({ type: 'emoji', text: b.textContent, size: 200 }); $('#emojis').hidden = true; });
$('#addEmoji').onclick = () => { $('#emojis').hidden = !$('#emojis').hidden; };

/* ---------- background UI ---------- */
function syncBgUI() {
  const b = st.bg;
  $$('[name=bgk]').forEach((r) => { r.checked = r.value === b.kind; });
  $('#bgc1').value = b.c1; $('#bgc2').value = b.c2; $('#bgang').value = b.angle;
  $('#gradRow').hidden = b.kind !== 'grad'; $('#c2Row').hidden = b.kind !== 'grad'; $('#photoRow').hidden = b.kind !== 'photo';
  $('#bgb').value = b.b; $('#bgcn').value = b.c; $('#bgs').value = b.s; $('#bgblur').value = b.blur; $('#bgdim').value = b.dim || 0;
}
$$('[name=bgk]').forEach((r) => r.onchange = () => { if (r.value === 'photo' && !st.bg.photo) { $('#bgPhoto').click(); syncBgUI(); return; } st.bg.kind = r.value; syncBgUI(); paintBg(); commit(); });
[['bgc1', 'c1'], ['bgc2', 'c2'], ['bgang', 'angle', true], ['bgb', 'b', true], ['bgcn', 'c', true], ['bgs', 's', true], ['bgblur', 'blur', true], ['bgdim', 'dim', true]].forEach(([id, k, num]) => {
  $('#' + id).oninput = (e) => { st.bg[k] = num ? +e.target.value : e.target.value; paintBg(); later(); };
});

/* ---------- size ---------- */
function setSize(sz, keep = true) {
  const [W, H] = SIZES[sz];
  if (keep) main.getChildren().forEach((n) => { const [cx, cy] = centerOf(n); n.x(n.x() + cx * (W / st.W) - cx); n.y(n.y() + cy * (H / st.H) - cy); sync(n); });
  st.size = sz; st.W = W; st.H = H;
  $$('[name=isize]').forEach((r) => { r.checked = r.value === sz; });
  fit(); paintBg(); stage.batchDraw();
}
$$('[name=isize]').forEach((r) => r.onchange = () => { setSize(r.value); commit(); });

/* ---------- templates ---------- */
const T = (W, H) => ({
  sale: { bg: { kind: 'grad', c1: '#7c3aed', c2: '#db2777', angle: 135 }, els: [
    { type: 'circle', r: W * 0.42, fill: '#ffffff', opacity: 0.08, x: W * 0.85, y: H * 0.12 },
    { type: 'text', text: 'فروش ویژه', size: 170, weight: 900, color: '#ffffff', style: 'shadow', cx: 0.5, cy: 0.34 },
    { type: 'star', r: 200, points: 16, fill: '#facc15', cx: 0.5, cy: 0.6 },
    { type: 'text', text: '۵۰٪\nتخفیف', size: 84, weight: 900, color: '#7c2d12', style: 'plain', cx: 0.5, cy: 0.6 },
    { type: 'text', text: 'فقط تا پایان هفته', size: 58, weight: 700, color: '#111827', style: 'box', bg: '#ffffff', cx: 0.5, cy: 0.84 }] },
  product: { bg: { kind: 'solid', c1: '#f5f5f4', c2: '#e7e5e4', angle: 90 }, els: [
    { type: 'rect', w: W * 0.78, h: H * 0.5, fill: '#d6d3d1', radius: 40, cx: 0.5, cy: 0.4 },
    { type: 'text', text: 'عکس محصول را اینجا بگذارید', size: 44, weight: 500, color: '#57534e', style: 'plain', cx: 0.5, cy: 0.4 },
    { type: 'text', text: 'محصول جدید', size: 110, weight: 900, color: '#1c1917', style: 'plain', cx: 0.5, cy: 0.74 },
    { type: 'text', text: '۴۹۰٬۰۰۰ تومان', size: 62, weight: 800, color: '#ffffff', style: 'box', bg: '#16a34a', cx: 0.5, cy: 0.87 }] },
  quote: { bg: { kind: 'grad', c1: '#0f172a', c2: '#1e293b', angle: 90 }, els: [
    { type: 'text', text: '«', size: 300, weight: 900, color: '#38bdf8', style: 'plain', cx: 0.5, cy: 0.27 },
    { type: 'text', text: 'موفقیت یعنی\nهر روز کمی بهتر از دیروز', size: 82, weight: 800, color: '#f8fafc', style: 'plain', cx: 0.5, cy: 0.5 },
    { type: 'rect', w: 160, h: 8, fill: '#38bdf8', radius: 4, cx: 0.5, cy: 0.66 },
    { type: 'text', text: 'نام صفحهٔ شما', size: 50, weight: 700, color: '#cbd5e1', style: 'plain', cx: 0.5, cy: 0.73 }] },
  story: { size: '9:16', bg: { kind: 'grad', c1: '#f97316', c2: '#e11d48', angle: 160 }, els: [
    { type: 'text', text: 'خبر مهم 📣', size: 70, weight: 800, color: '#ffffff', style: 'box', bg: '#7f1d1d', cx: 0.5, cy: 0.25 },
    { type: 'text', text: 'محصولات جدید\nرسید!', size: 130, weight: 900, color: '#ffffff', style: 'shadow', cx: 0.5, cy: 0.45 },
    { type: 'text', text: 'برای دیدن، لینک در بیو 👇', size: 58, weight: 700, color: '#e11d48', style: 'box', bg: '#ffffff', cx: 0.5, cy: 0.64 }] },
  prices: { bg: { kind: 'grad', c1: '#fde68a', c2: '#fbbf24', angle: 90 }, els: [
    { type: 'text', text: 'لیست قیمت', size: 120, weight: 900, color: '#78350f', style: 'plain', cx: 0.5, cy: 0.15 },
    ...[0, 1, 2, 3].map((i) => ({ type: 'rect', w: W * 0.84, h: 150, fill: '#ffffff', radius: 28, stroke: '#b45309', sw: 3, cx: 0.5, cy: 0.33 + i * 0.16 })),
    ...['محصول اول  •  ۱۲۰٬۰۰۰ تومان', 'محصول دوم  •  ۱۸۰٬۰۰۰ تومان', 'محصول سوم  •  ۲۵۰٬۰۰۰ تومان', 'محصول چهارم  •  ۳۲۰٬۰۰۰ تومان'].map((t, i) => ({ type: 'text', text: t, size: 54, weight: 700, color: '#451a03', style: 'plain', cx: 0.5, cy: 0.33 + i * 0.16 }))] },
  code: { bg: { kind: 'grad', c1: '#059669', c2: '#0d9488', angle: 120 }, els: [
    { type: 'text', text: 'کد تخفیف', size: 120, weight: 900, color: '#ffffff', style: 'shadow', cx: 0.5, cy: 0.33 },
    { type: 'rect', w: W * 0.72, h: 220, fill: '#ffffff', radius: 30, stroke: '#047857', sw: 8, dash: true, cx: 0.5, cy: 0.54 },
    { type: 'text', text: 'YALDA20', size: 110, weight: 900, color: '#065f46', style: 'plain', cx: 0.5, cy: 0.54 },
    { type: 'text', text: '۲۰٪ تخفیف برای خرید اول 🎁', size: 56, weight: 700, color: '#ecfdf5', style: 'plain', cx: 0.5, cy: 0.74 }] },
});
const TNAMES = { sale: 'فروش ویژه', product: 'محصول جدید', quote: 'جمله', story: 'استوری خبر', prices: 'لیست قیمت', code: 'کد تخفیف' };
function useTemplate(k) {
  const t0 = T(...SIZES[st.size]);
  if (t0[k].size && t0[k].size !== st.size) setSize(t0[k].size, false);
  const t = T(st.W, st.H)[k];
  main.destroyChildren(); select(null);
  st.bg = { ...st.bg, ...t.bg, kind: t.bg.kind };
  paintBg(); syncBgUI();
  for (const d of t.els) {
    const { cx, cy, ...rest } = d;
    if (cx === undefined) { add({ ...rest }, true); continue; }
    const n = add({ ...rest, x: 0, y: 0 }, true); const [x, y] = centerOf(n);
    n.x(n.x() + st.W * cx - x); n.y(n.y() + st.H * cy - y); sync(n);
  }
  main.batchDraw(); commit();
}
$('#tpls').innerHTML = Object.entries(TNAMES).map(([k, v]) => `<button type="button" class="btn sm tpl" data-t="${k}">${v}</button>`).join('');
$$('#tpls .tpl').forEach((b) => b.onclick = () => { if (main.getChildren().length && !confirm('طرح فعلی پاک شود و قالب جایگزین شود؟')) return; useTemplate(b.dataset.t); });

/* ---------- export ---------- */
function msg(t, err) { const m = $('#imsg2'); m.textContent = t; m.className = 'help' + (err ? ' err' : ''); m.hidden = !t; }
async function exportBlob(type) {
  select(null); gV.visible(false); gH.visible(false); ui.draw();
  const c = stage.toCanvas({ pixelRatio: 1 / scale });
  return new Promise((res) => c.toBlob(res, type, 0.93));
}
$('#exPng').onclick = async () => dl(await exportBlob('image/png'), 'studio-' + Date.now() + '.png');
$('#exJpg').onclick = async () => dl(await exportBlob('image/jpeg'), 'studio-' + Date.now() + '.jpg');
$('#exUse').onclick = async () => {
  try { await window.StudioHandoff.put(await exportBlob('image/jpeg')); location.href = $('#exUse').dataset.next; } catch { msg('انتقال ناموفق بود؛ عکس را دانلود و در زمان‌بندی انتخاب کنید', true); }
};
$('#clearAll').onclick = () => { if (!confirm('همه‌چیز پاک شود؟')) return; main.destroyChildren(); select(null); main.batchDraw(); commit(); };
function dl(blob, name) { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000); }
// an image made by the AI tab goes straight in as the background photo
window.studioUseImage = async (src) => { try { const b = await (await fetch(src)).blob(); const id = await loadImg(b); st.bg = { ...st.bg, kind: 'photo', photo: id }; syncBgUI(); paintBg(); commit(); $('#imaker').scrollIntoView({ behavior: 'smooth' }); } catch { msg('عکس به ادیتور منتقل نشد', true); } };

/* ---------- start ---------- */
(async () => {
  await document.fonts?.load('800 40px Vazirmatn', 'سلام');
  fit(); syncBgUI();
  if (!(await loadDraft())) useTemplate('sale');
  main.batchDraw(); hist();
  window.__img = { st, stage, main, exportBlob, useTemplate, add, descs };   // e2e tests
})();
