'use strict';
// Run Famo! alone (no TV remote, Alexa or Hue) for testing: node game/dev.js [port]
const http = require('http');
const { attachGame } = require('./index');
const port = Number(process.argv[2] || 3001);
const server = http.createServer((req, res) => {
  const p = new URL(req.url, 'http://x').pathname;
  if (!hub.handleHttp(req, res, p)) { res.writeHead(404); res.end('not found'); }
});
const hub = attachGame(server, { hostIp: process.env.FAMO_HOST || '127.0.0.1', port });
server.listen(port, '0.0.0.0');
