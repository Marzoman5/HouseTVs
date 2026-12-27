'use strict';
// Run Spyglass alone for testing: node spyglass/dev.js [port]   (SPY_HOST sets the QR address)
const http = require('http');
const { attachSpyglass } = require('./index');
const port = Number(process.argv[2] || 3002);
const server = http.createServer((req, res) => {
  const p = new URL(req.url, 'http://x').pathname;
  // shared with Famo!: the display font and the sound synth live in game/public
  const shared = { '/game/fonts/lilita-one.woff2': ['fonts/lilita-one.woff2', 'font/woff2'], '/game/sfx.js': ['sfx.js', 'application/javascript'] };
  if (shared[p]) {
    res.writeHead(200, { 'Content-Type': shared[p][1] });
    return require('fs').createReadStream(require('path').join(__dirname, '..', 'game', 'public', shared[p][0])).pipe(res);
  }
  if (!hub.handleHttp(req, res, p)) { res.writeHead(404); res.end('not found'); }
});
const hub = attachSpyglass(server, { hostIp: process.env.SPY_HOST || '127.0.0.1', port });
server.listen(port, '0.0.0.0');
