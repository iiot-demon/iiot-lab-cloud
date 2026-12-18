// Runs as the image's node-red user in a one-shot container sharing /data.
// No shell wrapper, and no edits to an unchanged flow or the live process.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

function sync(source, destination, checkOnly) {
  const desired = fs.readFileSync(source);
  JSON.parse(desired.toString('utf8'));
  const current = fs.existsSync(destination) ? fs.readFileSync(destination) : null;
  if (current && current.equals(desired)) return 'FLOW_SYNC_UNCHANGED';
  if (checkOnly) return 'FLOW_SYNC_REQUIRED';
  const suffix = Date.now() + '.' + crypto.randomBytes(6).toString('hex');
  if (current) {
    const backup = destination + '.backup.' + suffix;
    fs.copyFileSync(destination, backup, fs.constants.COPYFILE_EXCL);
    console.log('Previous flows backed up: ' + backup);
  }
  const temp = path.join(path.dirname(destination), '.flows.tmp.' + suffix);
  try {
    fs.writeFileSync(temp, desired, { flag: 'wx', mode: 0o640 });
    fs.renameSync(temp, destination);
  } finally {
    if (fs.existsSync(temp)) fs.unlinkSync(temp);
  }
  return 'FLOW_SYNC_CHANGED';
}
if (require.main === module) {
  console.log(sync('/opt/iiot/flows.json', '/data/flows.json', process.argv.includes('--check')));
}
module.exports = { sync };
