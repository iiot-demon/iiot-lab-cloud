const fs = require('node:fs');
const read = f => fs.readFileSync('/run/iiot-pki/web/'+f);
module.exports = {
    httpAdminRoot: false, // no editor or administrative API in the secure profile
    uiPort: 1880,
    uiHost: '0.0.0.0',
    https: {key:read('key.pem'), cert:read('cert.pem'), ca:read('ca.pem'),
            minVersion:'TLSv1.2', requestCert:true, rejectUnauthorized:true},
    httpNodeMiddleware: (req,res,next) => {
        const peer = req.socket.getPeerCertificate();
        if (!req.socket.authorized || !peer.subject || peer.subject.CN !== 'operator')
            return res.status(403).end('Operator certificate required');
        next();
    },
    flowFile: 'secure-flows.json',
    functionExternalModules: false,
};
