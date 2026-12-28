// node tests/zip.js <site dir> <out dir>: every choice of packages, built by the page's own code; <out dir>/hmgapi: the same for HMG-API
const fs = require('fs'), path = require('path');
const { Stick } = require('../site/stick.js');
const [site, out] = process.argv.slice(2);
const data = JSON.parse(fs.readFileSync(path.join(site, 'data.json')));
const blobs = {};
for (const p of data.packages) blobs[p.file] = new Uint8Array(fs.readFileSync(path.join(site, 'packages', p.file)));
const script = new Uint8Array(fs.readFileSync(path.join(site, 'NEMESIS.sh')));
const texts = {};
for (const x of Stick.licences(data.packages)) texts[x] = new Uint8Array(fs.readFileSync(path.join(site, 'licenses', x + '.txt')));
for (let m = 1; m < 1 << data.packages.length; m++) {
  const c = data.packages.filter((p, i) => m >> i & 1);
  fs.writeFileSync(path.join(out, c.map(p => p.key).join('-') + '.zip'), Buffer.concat(Stick.build(c, blobs, script, texts, 'id' + m, data.date)));
}
const mods = data.packages.filter(p => p.hmgapi);
for (const p of mods) blobs[p.hmgapi.file] = new Uint8Array(fs.readFileSync(path.join(site, 'packages', p.hmgapi.file)));
fs.mkdirSync(path.join(out, 'hmgapi'));
for (let m = 1; m < 1 << mods.length; m++) {
  const c = mods.filter((p, i) => m >> i & 1);
  fs.writeFileSync(path.join(out, 'hmgapi', c.map(p => p.key).join('-') + '.zip'), Buffer.concat(Stick.buildHmgapi(c, blobs, texts, data.date)));
}
