/* Studio AI image/video: the request is queued for this server's Hermes and polled until the file is ready.
   StudioAI(form, kind, {msg(text, busy), done(src, mime)}): form has prompt/ar/seconds/image fields and data-state="...ID...". */
window.StudioAI = function (form, kind, ui) {
  var key = 'studio_ai_' + kind, btn = form.querySelector('button');
  function busy(on) { btn.disabled = on; }
  function poll(id) {
    fetch(form.dataset.state.replace('ID', id), { credentials: 'same-origin' }).then(function (r) { return r.json(); }).then(function (j) {
      if (j.state === 'waiting' || j.state === 'running') {
        ui.msg(j.state === 'waiting' ? 'در صف هرمس… (تا یک دقیقه طول می‌کشد شروع شود)' : 'هرمس در حال ساخت است…', true);
        setTimeout(function () { poll(id); }, 8000); return;
      }
      localStorage.removeItem(key); busy(false);
      if (j.state === 'done') { ui.msg('', false); ui.done(j.src, j.mime); } else ui.msg(j.error || 'ناموفق بود', false);
    }).catch(function () { setTimeout(function () { poll(id); }, 15000); });
  }
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    if (!form.prompt.value.trim()) return;
    var fd = new FormData(form); fd.append('kind', kind);
    busy(true); ui.msg('در حال ارسال…', true);
    fetch(form.action, { method: 'POST', credentials: 'same-origin', headers: { 'X-CSRFToken': form.csrfmiddlewaretoken.value }, body: fd })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error); return j; }); })
      .then(function (j) { localStorage.setItem(key, j.id); poll(j.id); })
      .catch(function (x) { busy(false); ui.msg(x.message || 'ناموفق بود', false); });
  });
  var last = localStorage.getItem(key);
  if (last) { busy(true); poll(last); }
};
