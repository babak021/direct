/* Ready files: upload, record a voice, choose. One component for the library page, the template builder and the manual reply.
   dpFiles({box, files, selected, max, list:false (tools only), onChange(ids, files), onUpload(file)}) */
(function () {
  function fa (n) { return String(n).replace(/\d/g, function (d) { return '۰۱۲۳۴۵۶۷۸۹'[d] }) }
  function h (t, a, k) { var e = document.createElement(t); for (var x in a || {}) x === 'text' ? e.textContent = a[x] : e.setAttribute(x, a[x]); (k || []).forEach(function (c) { if (c) e.appendChild(c) }); return e }
  var KIND = { voice: 'ویس', image: 'عکس', pdf: 'PDF' }, MAXS = 120, MB = 1048576

  window.dpFiles = function (o) {
    var files = o.files || [], ids = (o.selected || []).filter(function (i) { return files.some(function (f) { return f.id === i }) }), max = o.max || Infinity
    var inp = h('input', { type: 'file', multiple: '', class: 'rf-in', accept: 'image/jpeg,image/png,application/pdf,audio/*,.m4a,.mp3,.ogg,.opus,.wav,.aac', 'aria-label': 'انتخاب فایل' })
    var up = h('button', { type: 'button', class: 'btn sm', text: '+ آپلود فایل' }), rb = h('button', { type: 'button', class: 'btn sm ghost' }, [h('i', { class: 'recdot', 'aria-hidden': 'true' }), h('span', { text: 'ضبط ویس' })])
    var msg = h('span', { class: 'help rf-msg', role: 'status' }), grid = h('div', { class: 'rf-grid' }), busy = 0
    function say (t, bad) { msg.textContent = t || ''; msg.classList.toggle('bad', !!bad) }

    function changed () { draw(); if (o.onChange) o.onChange(ids.slice(), ids.map(function (i) { return files.filter(function (f) { return f.id === i })[0] })) }
    function toggle (f) {
      var at = ids.indexOf(f.id)
      if (at > -1) ids.splice(at, 1)
      else if (ids.length >= max) return say('حداکثر ' + fa(max) + ' فایل قابل انتخاب است', true)
      else ids.push(f.id)
      say(''); changed()
    }
    function draw () {
      if (o.list === false) return
      grid.textContent = ''
      files.forEach(function (f) {
        var at = ids.indexOf(f.id)
        var b = h('button', { type: 'button', class: 'rf-pick', 'aria-pressed': String(at > -1) }, [
          f.kind === 'image' ? h('img', { src: f.url, alt: '', loading: 'lazy' }) : h('span', { class: 'rf-ico k-' + f.kind, text: f.kind === 'pdf' ? 'PDF' : fa(f.s) + ' ثانیه' }),
          h('span', { class: 'rf-name', dir: 'auto', text: f.name }), h('small', { text: KIND[f.kind] }), at > -1 ? h('b', { class: 'rf-n', text: fa(at + 1) }) : null])
        b.onclick = function () { toggle(f) }
        grid.appendChild(h('div', { class: 'rf-card' + (at > -1 ? ' on' : '') }, [b, f.kind === 'voice' ? h('audio', { controls: '', preload: 'none', src: f.url }) : null]))
      })
      if (!files.length) grid.appendChild(h('p', { class: 'help', text: 'هنوز فایلی اضافه نشده است؛ ویس، عکس یا PDF آپلود کنید.' }))
    }
    function send (list) {
      list = list.slice()
      var f = list.shift()
      if (!f) return
      var cap = /^image\//.test(f.type) ? 8 : f.type === 'application/pdf' ? 15 : 20   // the server checks again, by content
      if (f.size > cap * MB) { say('«' + f.name + '» بزرگ‌تر از ' + fa(cap) + ' مگابایت است', true); return send(list) }
      var d = new FormData(); d.append('file', f)
      busy++; up.disabled = rb.disabled = true; say('در حال آپلود «' + f.name + '»…')
      fetch('/files/upload/', { method: 'POST', body: d, headers: { 'X-CSRFToken': document.querySelector('[name=csrfmiddlewaretoken]').value } })
        .then(function (r) { return r.json().catch(function () { return { error: r.status === 413 ? 'حجم فایل زیاد است' : 'آپلود انجام نشد' } }) })
        .catch(function () { return { error: 'ارتباط با سرور قطع شد' } })
        .then(function (j) {
          busy--; up.disabled = rb.disabled = false
          if (j.error) say(j.error, true)
          else { files.unshift(j); say('«' + j.name + '» اضافه شد'); if (o.onUpload) o.onUpload(j); if (o.list !== false && ids.length < max) ids.push(j.id); changed() }
          send(list)
        })
    }
    up.onclick = function () { inp.click() }
    inp.onchange = function () { send([].slice.call(inp.files)); inp.value = '' }

    var rec = null, tick = null
    rb.onclick = function () {
      if (rec) return rec.stop()
      if (!navigator.mediaDevices || !window.MediaRecorder) return say('این مرورگر ضبط را پشتیبانی نمی‌کند؛ فایل صوتی آپلود کنید', true)
      navigator.mediaDevices.getUserMedia({ audio: true }).then(function (s) {
        var chunks = [], t0 = Date.now(), lab = rb.querySelector('span')
        rec = new MediaRecorder(s)
        rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data) }
        rec.onstop = function () {
          clearInterval(tick); s.getTracks().forEach(function (t) { t.stop() }); rb.classList.remove('on'); lab.textContent = 'ضبط ویس'
          var type = rec.mimeType || 'audio/webm', n = new Date(); rec = null
          if (chunks.length) send([new File(chunks, 'ویس ' + n.toLocaleDateString('fa-IR').replace(/\//g, '-') + ' ' + n.toLocaleTimeString('fa-IR', { hour: '2-digit', minute: '2-digit' }) + '.webm', { type: type })])
        }
        rec.start(); rb.classList.add('on'); lab.textContent = 'توقف ضبط'
        tick = setInterval(function () { var x = Math.floor((Date.now() - t0) / 1000); say('در حال ضبط… ' + fa(x) + ' ثانیه (حداکثر ۲ دقیقه)'); if (x >= MAXS && rec) rec.stop() }, 250)
      }).catch(function (e) { say(e && e.name === 'NotAllowedError' ? 'دسترسی به میکروفون داده نشد. از نوار آدرس مرورگر اجازه بدهید' : 'میکروفون پیدا نشد', true) })
    }
    o.box.appendChild(h('div', { class: 'rf-tools' }, [up, rb, inp, msg])); if (o.list !== false) o.box.appendChild(grid)
    changed()
    return { ids: function () { return ids.slice() }, busy: function () { return busy > 0 || !!rec } }
  }
})()
