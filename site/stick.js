// The drive's files for a choice of packages, and a zip of them. The text files must stay the
// same as build.py's stick_files() and hmgapi_files() (tests/test.py compares them). No libraries.
(function (root) {
  'use strict';

  function restart(p) { return p.restarts ? 'self' : p.needsRestart ? 'needs' : 'no'; }

  function notice(pkgs, file) {
    var r = ["Each package on this drive is its author's own, unchanged, under its own licence.",
      'The licence texts are in this folder.', ''];
    pkgs.forEach(function (p) {
      r.push(p.name + ' ' + p.tag + ' (' + file(p) + ')', '  ' + p.copyright,
        '  Licence: ' + p.licence.map(function (x) { return x + '.txt'; }).join(', '),
        '  Source code: https://github.com/' + p.repo + '/tree/' + p.tag);
      if (p.author) r.push('  A copy of the source code: https://github.com/zpoon/gen5w-glovebox/releases');
      r.push('');
    });
    return r.join('\n');
  }

  function licences(pkgs) {
    var all = {};
    pkgs.forEach(function (p) { p.licence.forEach(function (x) { all[x] = 1; }); });
    return Object.keys(all).sort();
  }

  function stickFiles(pkgs, stickId, date) {
    var paths = pkgs.map(function (p) { return 'packages/' + p.file; });
    var out = {};
    if (pkgs.length === 1) {   // NEMESIS's own install, with its own prompts and progress
      out['NEMESIS.data'] = '[nemesis]\nversion=1.0\ntype=install\npath=' + paths[0] + '\n';
    } else {
      // the comment names the packages: Evergreen looks for its file name here before it reads option files
      out['NEMESIS.data'] = '[nemesis]\nversion=1.0\ntype=execute\npath=NEMESIS.sh\n# installs: ' + paths.join(', ') + '\n';
      out.STICK = 'stick ' + stickId + '\n' + pkgs.map(function (p) {
        return ['package', p.file, p.id, p.name, p.version, restart(p), p.build].join('|') + '\n';
      }).join('');
    }
    var last = pkgs[pkgs.length - 1];
    var r = ['Gen5W Glovebox (' + date + ')', '',
      "1. Extract this zip to the top level of a USB drive (FAT32 or exFAT), so NEMESIS.data",
      "   and the packages folder are at the drive's root.",
      '2. Park, with the car on and the head unit fully started, then plug the drive in.',
      '3. Answer Yes. ' + (pkgs.length === 1 ? 'NEMESIS installs ' + last.name + '.'
        : 'Everything on the drive is installed, one after the other.')];
    if (last.restarts) r.push('4. The head unit restarts at the end. Take the drive out while it restarts.');
    else if (pkgs.some(function (p) { return p.needsRestart; })) {
      r.push("4. Restart the head unit when it's done: choose Restart Now if NEMESIS asks. Then take the drive out.");
    }
    r.push('', "Leave the drive in until it's done. You need NEMESIS on the head unit already.", '', 'On the drive:');
    pkgs.forEach(function (p) {
      r.push('  ' + p.name + ' ' + p.tag + ': https://github.com/' + p.repo + '/releases/tag/' + p.tag
        + (p.author ? ' (by ' + p.author + ')' : ''));
    });
    out['README.txt'] = r.join('\n') + '\n';
    out['LICENSES/NOTICE.txt'] = notice(pkgs, function (p) { return p.file; });
    return out;
  }

  // the newest HMG-API any of them needs
  function needs(pkgs) {
    return pkgs.map(function (p) { return p.hmgapi.needs; }).sort(function (a, b) {
      a = a.split('.').map(Number); b = b.split('.').map(Number);
      for (var i = 0; i < Math.max(a.length, b.length); i++) if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) - (b[i] || 0);
      return 0;
    }).pop();
  }

  // the same for a drive for HMG-API: its app installs the mods in HMGAPI/updates
  function hmgapiFiles(pkgs, date) {
    var r = ['Gen5W Glovebox for HMG-API (' + date + ')', '',
      '1. Extract this zip to the top level of a USB drive (FAT32 or exFAT), so the HMGAPI folder',
      "   is at the drive's root.",
      '2. Park, with the car on and the head unit fully started, then plug the drive in.',
      '3. Open the HMG-API app and tap Check USB updates.',
      '4. Tap ' + pkgs.map(function (p) { return p.name; }).join(' and ') + ' to install, then go back and tap Apply changes.',
      '', 'You need HMG-API ' + needs(pkgs) + ' or newer on the head unit already.',
      'Have the NEMESIS version of one of these? Uninstall it in NEMESIS Manager first.', '', 'On the drive:'];
    pkgs.forEach(function (p) { r.push('  ' + p.name + ' ' + p.tag + ': https://github.com/' + p.repo + '/releases/tag/' + p.tag); });
    return { 'README.txt': r.join('\n') + '\n', 'LICENSES/NOTICE.txt': notice(pkgs, function (p) { return p.hmgapi.file; }) };
  }

  var table = null;
  function crc32(b) {
    if (!table) {
      table = new Uint32Array(256);
      for (var n = 0; n < 256; n++) {
        var c = n;
        for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
        table[n] = c >>> 0;
      }
    }
    var crc = 0xFFFFFFFF;
    for (var i = 0; i < b.length; i++) crc = table[(crc ^ b[i]) & 255] ^ (crc >>> 8);
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }

  // files: [[name, Uint8Array]]; stored, not compressed (the packages are zips already)
  function zip(files, when) {
    var enc = new TextEncoder(), parts = [], central = [], at = 0;
    var d = when || new Date();
    var time = d.getHours() << 11 | d.getMinutes() << 5 | d.getSeconds() >> 1;
    var day = Math.max(0, d.getFullYear() - 1980) << 9 | (d.getMonth() + 1) << 5 | d.getDate();
    function head(size) { var v = new DataView(new ArrayBuffer(size)); return v; }
    files.forEach(function (f) {
      var name = enc.encode(f[0]), data = f[1], crc = crc32(data);
      var l = head(30), c = head(46);
      l.setUint32(0, 0x04034b50, true); l.setUint16(4, 20, true);
      c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true);
      [[l, 10], [c, 12]].forEach(function (x) {
        var v = x[0], o = x[1];
        v.setUint16(o, time, true); v.setUint16(o + 2, day, true); v.setUint32(o + 4, crc, true);
        v.setUint32(o + 8, data.length, true); v.setUint32(o + 12, data.length, true); v.setUint16(o + 16, name.length, true);
      });
      c.setUint32(42, at, true);
      parts.push(new Uint8Array(l.buffer), name, data);
      central.push(new Uint8Array(c.buffer), name);
      at += 30 + name.length + data.length;
    });
    var size = central.reduce(function (n, b) { return n + b.length; }, 0), e = head(22);
    e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true);
    e.setUint32(12, size, true); e.setUint32(16, at, true);
    return parts.concat(central, [new Uint8Array(e.buffer)]);
  }

  // pkgs in install order, blobs: file name -> Uint8Array, script: NEMESIS.sh's bytes,
  // texts: licence name -> Uint8Array (those of licences(pkgs))
  function build(pkgs, blobs, script, texts, stickId, date, when) {
    var enc = new TextEncoder(), text = stickFiles(pkgs, stickId, date);
    var files = Object.keys(text).map(function (n) { return [n, enc.encode(text[n])]; });
    if (pkgs.length > 1) files.push(['NEMESIS.sh', script]);
    licences(pkgs).forEach(function (x) { files.push(['LICENSES/' + x + '.txt', texts[x]]); });
    pkgs.forEach(function (p) { files.push(['packages/' + p.file, blobs[p.file]]); });
    return zip(files, when);
  }

  // the drive for HMG-API; blobs: the mods' file names -> Uint8Array
  function buildHmgapi(pkgs, blobs, texts, date, when) {
    var enc = new TextEncoder(), text = hmgapiFiles(pkgs, date);
    var files = Object.keys(text).map(function (n) { return [n, enc.encode(text[n])]; });
    licences(pkgs).forEach(function (x) { files.push(['LICENSES/' + x + '.txt', texts[x]]); });
    pkgs.forEach(function (p) { files.push(['HMGAPI/updates/' + p.hmgapi.file, blobs[p.hmgapi.file]]); });
    return zip(files, when);
  }

  root.Stick = { stickFiles: stickFiles, licences: licences, zip: zip, build: build, hmgapiFiles: hmgapiFiles, buildHmgapi: buildHmgapi, needs: needs };
})(typeof module === 'object' && module.exports ? module.exports : window);
