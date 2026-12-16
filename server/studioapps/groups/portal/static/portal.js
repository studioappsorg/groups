/* Groups: small things that make the community nicer. Everything works without it.
 * - the time zone, sent once so times show in the reader's own;
 * - See more on long posts;
 * - video players that load only when someone presses play (nothing from YouTube or Vimeo before);
 * - Like without reloading the page; Share copies the post's address;
 * - the composer's Video link and file pickers;
 * - behind StudioHub, forms carry the security token as a header (the gateway checks it).
 */
(function () {
  'use strict';
  var body = document.body;
  var csrf = body.getAttribute('data-csrf') || '';
  var base = body.getAttribute('data-base') || '';
  var hub = body.hasAttribute('data-hub');

  // The time zone, once.
  var saved = body.getAttribute('data-zone');
  try {
    var tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (csrf && tz && tz !== saved) {
      var f = new FormData(); f.append('csrf', csrf); f.append('tz', tz);
      fetch(base + '/zone', { method: 'POST', body: f, credentials: 'same-origin', headers: hub ? { 'X-CSRF-Token': csrf } : {} });
    }
    document.querySelectorAll('input[name=tz]').forEach(function (i) { i.value = tz || ''; });
  } catch (e) { /* older browsers: the business's time zone */ }

  // See more.
  document.querySelectorAll('[data-long]').forEach(function (el) {
    el.classList.add('clip');
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'seemore'; b.textContent = 'See more';
    b.addEventListener('click', function () { el.classList.remove('clip'); b.remove(); });
    el.after(b);
  });

  // Players load on press.
  document.querySelectorAll('[data-player]').forEach(function (box) {
    var button = box.querySelector('.player__play');
    if (!button) return;
    button.addEventListener('click', function (e) {
      e.preventDefault();
      var frame = document.createElement('iframe');
      frame.src = box.getAttribute('data-player');
      frame.allow = 'autoplay; fullscreen; picture-in-picture; encrypted-media';
      frame.allowFullscreen = true;
      frame.title = box.getAttribute('data-title') || 'Video';
      box.innerHTML = ''; box.appendChild(frame);
    });
  });

  // Like without reloading.
  document.querySelectorAll('form[data-like]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var button = form.querySelector('button');
      fetch(form.action, { method: 'POST', body: new FormData(form), credentials: 'same-origin',
        headers: Object.assign({ Accept: 'application/json' }, hub ? { 'X-CSRF-Token': csrf } : {}) })
        .then(function (r) { if (r.redirected || !r.ok) { window.location = r.url || form.action; return null; } return r.json(); })
        .then(function (d) {
          if (!d) return;
          button.setAttribute('aria-pressed', d.liked ? 'true' : 'false');
          var count = document.getElementById(form.getAttribute('data-like'));
          if (count) { count.textContent = d.likes ? (d.likes + (d.likes === 1 ? ' like' : ' likes')) : ''; }
        });
    });
  });

  // Share: copy the post's address.
  document.querySelectorAll('[data-share]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      if (!navigator.clipboard) return;
      e.preventDefault();
      navigator.clipboard.writeText(a.getAttribute('data-share')).then(function () {
        var was = a.lastChild.textContent; a.lastChild.textContent = ' Link copied';
        setTimeout(function () { a.lastChild.textContent = was; }, 2000);
      });
    });
  });

  // The composer: show the video box, say which files were picked.
  document.querySelectorAll('[data-show]').forEach(function (b) {
    b.addEventListener('click', function () {
      var el = document.getElementById(b.getAttribute('data-show'));
      if (el) { el.hidden = false; var i = el.querySelector('input'); if (i) i.focus(); }
    });
  });
  document.querySelectorAll('input[type=file][data-chosen]').forEach(function (input) {
    input.addEventListener('change', function () {
      var out = document.getElementById(input.getAttribute('data-chosen'));
      if (out) out.textContent = Array.prototype.map.call(input.files, function (f) { return f.name; }).join(', ');
    });
  });
  document.querySelectorAll('[data-reply]').forEach(function (b) {
    b.addEventListener('click', function () {
      var form = document.getElementById(b.getAttribute('data-reply'));
      if (form) { form.hidden = false; form.querySelector('textarea').focus(); }
    });
  });
  document.querySelectorAll('[data-edit]').forEach(function (b) {
    b.addEventListener('click', function () {
      var form = document.getElementById(b.getAttribute('data-edit'));
      if (form) { form.hidden = false; form.querySelector('textarea').focus(); }
      var menu = b.closest('details'); if (menu) menu.open = false;
    });
  });
  document.querySelectorAll('[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (e) { if (!window.confirm(form.getAttribute('data-confirm'))) e.preventDefault(); });
  });

  // Behind StudioHub the gateway wants the token as a header, which a plain form can't send.
  if (hub && csrf && window.fetch) {
    document.querySelectorAll('form[method=post]:not([data-like])').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (e.defaultPrevented) return;
        e.preventDefault();
        fetch(form.action, { method: 'POST', body: new FormData(form), credentials: 'same-origin', headers: { 'X-CSRF-Token': csrf } })
          .then(function (r) { return r.text().then(function (t) { return { r: r, t: t }; }); })
          .then(function (x) {
            if (x.r.redirected) { window.location = x.r.url; return; }
            document.open(); document.write(x.t); document.close();
          });
      });
    });
  }
})();
