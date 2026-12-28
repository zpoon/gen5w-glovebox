'use strict';
// Picks packages, fetches them from this site (GitHub's own downloads can't be read by a page),
// checks them against data.json and puts the drive's zip together here (stick.js).
// ?p=evergreen,kilowatch preselects: each project can link here with its own ticked. &for=hmgapi: the drive for HMG-API.
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var data = null, busy = false, cache = {};

  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function mb(n) { return n >= 1e6 ? (n / 1e6).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1000)) + ' KB'; }

  function hmgapi() { return $('for-hmgapi').checked; }

  function chosen() {
    return data.packages.filter(function (p) { return $('p-' + p.key).checked && (!hmgapi() || p.hmgapi); });
  }

  // the file that goes on this drive: the NEMESIS package or the HMG-API mod
  function part(p) { return hmgapi() ? p.hmgapi : p; }

  function names(list) {
    var n = list.map(function (p) { return p.name; });
    return n.length < 2 ? n.join('') : n.slice(0, -1).join(', ') + ' and ' + n[n.length - 1];
  }

  function say(text, bad) { $('said').textContent = text; $('said').className = bad ? 'bad' : ''; }

  function update() {
    var c = chosen(), size = c.reduce(function (n, p) { return n + part(p).size; }, 0), h = hmgapi();
    data.packages.forEach(function (p) { $('p-' + p.key).parentNode.hidden = h && !p.hmgapi; });
    $('community').hidden = !data.packages.some(function (p) { return p.author && (!h || p.hmgapi); });
    document.querySelectorAll('[data-for]').forEach(function (e) { e.hidden = (e.getAttribute('data-for') === 'hmgapi') !== h; });
    $('needs').textContent = window.Stick.needs(data.packages.filter(function (p) { return p.hmgapi; }));
    $('go').disabled = busy || !c.length;
    $('go').textContent = c.length ? 'Download USB zip (' + mb(size) + ')' : 'Download USB zip';
    if (!busy) say(c.length ? names(c) : 'Tick at least one.');
    var s = $('steps'), last = c[c.length - 1], needs = c.some(function (p) { return p.needsRestart; });
    s.textContent = '';
    (h ? ['Extract the zip to the top level of a USB drive (FAT32 or exFAT), not into a folder.',
      'Park with the car on, wait until the head unit has fully started, and plug the drive in.',
      'Open the HMG-API app and tap Check USB updates.',
      'Tap ' + (c.length ? names(c) : 'each mod') + ' to install, then go back and tap Apply changes.'
    ] : ['Extract the zip to the top level of a USB drive (FAT32 or exFAT), not into a folder.',
      'Park with the car on, wait until the head unit has fully started, and plug the drive in.',
      c.length === 1 ? 'Answer Yes when NEMESIS asks to install ' + last.name + '.'
        : 'Answer Yes once. ' + (c.length ? names(c) : 'Everything') + ' install one after the other.',
      last && last.restarts ? 'Leave the drive in and stay parked. The head unit restarts at the end: take the drive out then.'
        : needs ? "Stay parked, and restart the head unit when it's done (choose Restart Now if NEMESIS asks). Then take the drive out."
        : "Take the drive out when NEMESIS says it's done."
    ]).forEach(function (t) { s.appendChild(el('li', t)); });
  }

  function link(text, href) {
    var a = el('a', text);
    a.href = href; a.target = '_blank'; a.rel = 'noopener';
    return a;
  }

  function card(p, on) {
    var l = el('label', '', 'pkg'), img = el('img'), d = el('div'), i = el('input');
    if (p.icon) img.src = 'icons/' + p.key + '.png'; else img = el('span', p.name.charAt(0), 'letter');
    if (p.icon) img.alt = '';
    d.appendChild(el('strong', p.name));
    d.appendChild(el('small', p.tag.replace(/^v/, '') + (p.beta ? ' (beta)' : '')));
    d.appendChild(el('p', p.what));
    var cars = el('p', p.cars + '.', 'cars');
    if (p.carsLink) { cars.appendChild(document.createTextNode(' ')); cars.appendChild(link(p.author ? 'See which' : 'Check your car', p.carsLink)); }
    d.appendChild(cars);
    if (p.warn) {
      var w = el('p', p.warn + ' ', 'warn');
      w.appendChild(link(p.warnText, p.warnLink));
      d.appendChild(w);
    }
    if (p.author) {
      var by = el('p', 'By ' + p.author + ' · ', 'cars');
      by.appendChild(link(p.licence[0], 'licenses/' + p.licence[0] + '.txt'));
      by.appendChild(document.createTextNode(' · '));
      by.appendChild(link('Project and source', 'https://github.com/' + p.repo));
      d.appendChild(by);
    }
    i.type = 'checkbox'; i.id = 'p-' + p.key; i.checked = on;
    i.addEventListener('change', update);
    l.appendChild(img); l.appendChild(d); l.appendChild(i);
    return l;
  }

  function show() {
    var want = (new URLSearchParams(location.search).get('p') || '').split(','), list = $('list');
    var some = data.packages.some(function (p) { return want.indexOf(p.key) >= 0; });
    list.textContent = '';
    $('others').textContent = '';
    // install order has the biggest last: show it first
    data.packages.slice().reverse().forEach(function (p) {
      (p.author ? $('others') : list).appendChild(card(p, some ? want.indexOf(p.key) >= 0 : !p.author));
    });
    $('system').hidden = false;
    update();
  }

  function get(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error(url + ': ' + r.status);
      return r.arrayBuffer();
    }).then(function (b) { return new Uint8Array(b); });
  }

  function sha256(bytes) {
    return crypto.subtle.digest('SHA-256', bytes).then(function (h) {
      return Array.prototype.map.call(new Uint8Array(h), function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
    });
  }

  function fetchPackage(whole) {
    var p = part(whole);
    if (cache[p.file]) return Promise.resolve(cache[p.file]);
    // the hash in the address: a cached copy of an older version is never used
    return get('packages/' + p.file + '?' + p.sha256.slice(0, 12)).then(function (b) {
      return sha256(b).then(function (h) {
        if (h !== p.sha256) throw new Error(whole.name + ' did not download completely');
        cache[p.file] = b;
        return b;
      });
    });
  }

  $('form').addEventListener('submit', function (e) {
    e.preventDefault();
    var c = data ? chosen() : [];
    if (busy || !c.length) return;
    busy = true; update(); say('Getting ' + names(c) + '…');
    var lic = window.Stick.licences(c), h = hmgapi();   // as it was on the click
    Promise.all([get('NEMESIS.sh')].concat(c.map(fetchPackage), lic.map(function (x) { return get('licenses/' + x + '.txt'); }))).then(function (got) {
      var blobs = {}, texts = {};
      c.forEach(function (p, i) { blobs[h ? p.hmgapi.file : p.file] = got[i + 1]; });
      lic.forEach(function (x, i) { texts[x] = got[1 + c.length + i]; });
      var id = Array.prototype.map.call(crypto.getRandomValues(new Uint8Array(8)), function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
      var url = URL.createObjectURL(new Blob(h ? window.Stick.buildHmgapi(c, blobs, texts, data.date) : window.Stick.build(c, blobs, got[0], texts, id, data.date), { type: 'application/zip' }));
      var a = el('a');
      a.href = url; a.download = 'gen5w-glovebox-' + (h ? 'hmgapi-' : '') + c.map(function (p) { return p.key; }).join('-') + '.zip';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
      busy = false; update(); say('Downloaded. Now extract it to your USB drive.');
    }).catch(function (err) {
      busy = false; update(); say("That didn't work (" + err.message + '). Check your connection and try again.', true);
    });
  });

  if (new URLSearchParams(location.search).get('for') === 'hmgapi') $('for-hmgapi').checked = true;
  ['for-nemesis', 'for-hmgapi'].forEach(function (id) { $(id).addEventListener('change', update); });

  fetch('data.json', { cache: 'no-cache' }).then(function (r) {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }).then(function (d) { data = d; show(); }).catch(function () {
    $('list').textContent = '';
    $('list').appendChild(el('p', "The list of packages didn't load. Reload the page to try again."));
  });
})();
