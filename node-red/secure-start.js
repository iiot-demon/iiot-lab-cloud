// Derive the secure flow from the versioned insecure flow without modifying it.
const fs = require('node:fs');
const { spawn } = require('node:child_process');
const flows = JSON.parse(fs.readFileSync('/opt/iiot/flows.json', 'utf8'));
const broker = flows.find(n => n.id === 'cloud-mqtt' && n.type === 'mqtt-broker');
if (!broker || flows.some(n => n.id === 'iiot-mqtt-tls')) throw new Error('Unexpected base flow');
broker.usetls = true; broker.tls = 'iiot-mqtt-tls';
flows.push({id:'iiot-mqtt-tls', type:'tls-config', name:'IIoT MQTT mTLS',
    cert:'/run/iiot-pki/mqtt/cert.pem', key:'/run/iiot-pki/mqtt/key.pem',
    ca:'/run/iiot-pki/mqtt/ca.pem', verifyservercert:true, servername:'cloud-broker',
    alpnprotocol:''});
fs.writeFileSync('/data/secure-flows.json', JSON.stringify(flows), {mode:0o600});
const child = spawn(process.execPath, ['/usr/src/node-red/node_modules/node-red/red.js','--userDir','/data','--settings','/opt/iiot/secure-settings.js','/data/secure-flows.json'], {stdio:'inherit'});
for (const signal of ['SIGINT','SIGTERM']) process.on(signal, () => child.kill(signal));
child.on('exit', code => process.exit(code === null ? 1 : code));
