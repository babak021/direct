/* Hands a finished video (and its cover) or an image from the studio to the schedule page through IndexedDB (stays on this device). */
window.StudioHandoff = (function () {
  const open = () => new Promise((res, rej) => { const r = indexedDB.open('studio', 1); r.onupgradeneeded = () => r.result.createObjectStore('h'); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
  const tx = async (mode, fn) => { const db = await open(); return new Promise((res, rej) => { const t = db.transaction('h', mode), q = fn(t.objectStore('h')); t.oncomplete = () => res(q && q.result); t.onerror = () => rej(t.error); }); };
  return {
    put: (blob, cover) => tx('readwrite', (s) => { s.put(blob, 'video'); if (cover) s.put(cover, 'cover'); else s.delete('cover'); }),
    take: async () => { const b = await tx('readonly', (s) => s.get('video')); await tx('readwrite', (s) => s.delete('video')); return b; },
    takeCover: async () => { const b = await tx('readonly', (s) => s.get('cover')); await tx('readwrite', (s) => s.delete('cover')); return b; },
  };
})();
