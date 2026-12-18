const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { sync } = require('../node-red/sync-flows.js');

test('compare, preserve and atomically replace old flows', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'iiot-flows-'));
  try {
    const source = path.join(dir, 'source.json');
    const dest = path.join(dir, 'flows.json');
    fs.writeFileSync(source, '[{"id":"new"}]');
    fs.writeFileSync(dest, '[{"id":"old"}]');
    assert.equal(sync(source, dest, true), 'FLOW_SYNC_REQUIRED');
    assert.equal(fs.readFileSync(dest, 'utf8'), '[{"id":"old"}]');
    assert.equal(sync(source, dest, false), 'FLOW_SYNC_CHANGED');
    assert.equal(fs.readFileSync(dest, 'utf8'), '[{"id":"new"}]');
    const backups = fs.readdirSync(dir).filter(p => p.startsWith('flows.json.backup.'));
    assert.equal(backups.length, 1);
    assert.equal(fs.readFileSync(path.join(dir, backups[0]), 'utf8'), '[{"id":"old"}]');
    assert.equal(sync(source, dest, false), 'FLOW_SYNC_UNCHANGED');
    assert.equal(fs.readdirSync(dir).filter(p => p.startsWith('flows.json.backup.')).length, 1);
  } finally {
    fs.rmSync(dir, {recursive:true, force:true});
  }
});
