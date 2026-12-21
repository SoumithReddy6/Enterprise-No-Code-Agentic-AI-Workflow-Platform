const fs = require('node:fs');
const assert = require('node:assert/strict');
const semver = require('/usr/local/lib/node_modules/npm/node_modules/semver');
const read = (which, file) => JSON.parse(fs.readFileSync(which + '/frontend/' + file));
const parent = read('parent', 'package-lock.json');
const head = read('head', 'package-lock.json');
const oldPin = read('parent', 'package.json');
const newPin = read('head', 'package.json');
const pathKey = 'node_modules/vite';
const groups = ['dependencies', 'optionalDependencies', 'peerDependencies', 'devDependencies'];
function resolve(packages, from, name) {
  // npm's ancestor node_modules lookup, including nested scoped packages.
  let base = from;
  while (true) {
    const candidate = (base ? base + '/' : '') + 'node_modules/' + name;
    if (Object.hasOwn(packages, candidate)) return candidate;
    if (!base) return null;
    const i = base.lastIndexOf('/node_modules/');
    base = i < 0 ? '' : base.slice(0, i);
  }
}
function edges(packages, from) {
  return groups.flatMap(group => Object.entries(packages[from][group] || {}).map(([name, range]) => ({
    from, group, name, range, to: resolve(packages, from, name)
  })));
}
function reachable(packages, start) {
  const found = new Map([[start, null]]);
  const queue = [start];
  for (const from of queue) {
    for (const edge of edges(packages, from)) {
      if (edge.to && !found.has(edge.to)) {
        found.set(edge.to, edge);
        queue.push(edge.to);
      }
    }
  }
  return found;
}
function chain(found, to) {
  const result = [];
  for (let edge = found.get(to); edge; edge = found.get(edge.from)) {
    result.unshift(edge.group + ':' + edge.to);
  }
  return result;
}
const {packages: old, ...oldTop} = parent;
const {packages: current, ...newTop} = head;
assert.deepEqual(newTop, oldTop);
assert.equal(oldPin.devDependencies.vite, '8.2.4');
assert.equal(newPin.devDependencies.vite, '8.2.6');
oldPin.devDependencies.vite = '8.2.6';
assert.deepEqual(newPin, oldPin);
assert.equal(Object.hasOwn(newPin, 'overrides'), false);
assert.deepEqual(read('head', 'audit-exceptions.json'), read('parent', 'audit-exceptions.json'));
assert.deepEqual(read('head', 'audit-exceptions.json').exceptions, []);
const expectedRoot = structuredClone(old['']);
expectedRoot.devDependencies.vite = '8.2.6';
assert.deepEqual(current[''], expectedRoot);
const found = reachable(current, pathKey);
const changed = [];
const keys = [...new Set([...Object.keys(old), ...Object.keys(current)])].sort();
for (const key of keys) {
  if (JSON.stringify(old[key]) === JSON.stringify(current[key])) continue;
  const a = old[key] || {};
  const b = current[key] || {};
  const fields = [...new Set([...Object.keys(a), ...Object.keys(b)])].filter(k => JSON.stringify(a[k]) !== JSON.stringify(b[k]));
  changed.push({key, before: a.version || null, after: b.version || null, fields, path: key === '' ? ['root pin'] : chain(found,key)});
  assert(current[key], 'removed package ' + key);
  assert(key === '' || found.has(key), 'outside vite subtree: ' + key);
}
console.log('LOCK DIFF (all packages including root)');
for (const row of changed) console.log(JSON.stringify(row));
console.log('Entry counts:', Object.keys(old).length, '->', Object.keys(current).length);
console.log('Existing version changes:', changed.filter(x => x.before && x.after && x.before !== x.after).length);
console.log('Added packages:', changed.filter(x => x.before === null && x.key !== '').length);
console.log('Root, policy, overrides and top-level lock keys: PASS');
for (const [label, packages] of [['parent',old], ['head',current]]) {
  console.log('\nALL DECLARED INBOUND EDGES TO SHARED WASM RUNTIME (' + label + ')');
  for (const key of Object.keys(packages)) {
    for (const edge of edges(packages,key).filter(e => e.name === '@napi-rs/wasm-runtime')) {
      assert(edge.to);
      const version = packages[edge.to].version;
      assert(semver.satisfies(version,edge.range), JSON.stringify(edge));
      console.log(JSON.stringify({...edge, version, satisfies:true, bundled:packages[key].bundleDependencies?.includes(edge.name)||false}));
    }
  }
}
console.log('\nALL HEAD EDGES INTO CHANGED PACKAGES OR OUT OF CHANGED PACKAGES (resolved)');
const changedSet = new Set(changed.map(row => row.key).filter(Boolean));
let edgesChecked = 0;
for (const key of Object.keys(current)) {
  for (const edge of edges(current,key)) {
    if (!edge.to || !(changedSet.has(key) || changedSet.has(edge.to))) continue;
    const version = current[edge.to].version;
    if (!semver.validRange(edge.range)) throw Error('unexpected non-semver range ' + JSON.stringify(edge));
    assert(semver.satisfies(version,edge.range), JSON.stringify({...edge,version}));
    console.log(JSON.stringify({...edge,version,satisfies:true}));
    edgesChecked++;
  }
}
console.log('PASS:', edgesChecked, 'resolved incident dependency ranges checked');
console.log('Vite 8.2.4 in stated advisory:', semver.satisfies('8.2.4','>=8.2.0 <8.2.5'));
console.log('Vite 8.2.6 in stated advisory:', semver.satisfies('8.2.6','>=8.2.0 <8.2.5'));
assert.equal(semver.satisfies('8.2.4','>=8.2.0 <8.2.5'),true);
assert.equal(semver.satisfies('8.2.6','>=8.2.0 <8.2.5'),false);
