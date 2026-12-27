'use strict';
// Famo! game server: mounts onto the existing HouseTVs HTTP server (port 3000,
// already open in the firewall). Phones open /play, the TV app shows /table.
//   GET  /play            phone page          GET /table   TV page
//   GET  /game/<file>     static assets       GET /game/qr.svg   join QR code
//   GET  /game/ping       health check (CORS open, for the TV loader)
//   WS   /game/ws         live game channel
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const WebSocket = require('ws');
const QRCode = require('qrcode');
const { Game } = require('./engine');

const PUB = path.join(__dirname, 'public');
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png', '.woff2': 'font/woff2' };
const AUTO_MOVE_MS = 3000; // a disconnected player's turn is taken after this

function attachGame(server, { hostIp, port, log = console.log }) {
  const joinUrl = `http://${hostIp}:${port}/play`;
  const game = new Game();
  const sockets = new Set();          // { ws, role: 'tv'|'player', pid }
  const tokens = new Map();           // private rejoin token -> public player id
  let qrSvg = null;
  let autoTimer = null;
  QRCode.toString(joinUrl, { type: 'svg', margin: 1, errorCorrectionLevel: 'M',
    color: { dark: '#14102bff', light: '#ffffffff' } })
    .then((s) => { qrSvg = s; })
    .catch((e) => log('QR error: ' + e.message));

  function send(ws, msg) { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); }

  function broadcast() {
    const pub = { ...game.publicState(), joinUrl };
    for (const s of sockets) {
      if (s.role === 'tv') send(s.ws, { t: 'state', state: pub });
      else if (s.role === 'player' && s.pid) send(s.ws, { t: 'state', state: pub, me: game.privateState(s.pid) });
    }
    scheduleAutoMove();
  }

  function isOnline(pid) {
    for (const s of sockets) if (s.pid === pid && !s.hidden && s.ws.readyState === WebSocket.OPEN) return true;
    return false;
  }

  function scheduleAutoMove() {
    clearTimeout(autoTimer);
    const cur = game.phase === 'playing' ? game.current() : null;
    if (!cur || cur.connected) return;
    const pid = cur.id;
    autoTimer = setTimeout(() => {
      if (game.current() && game.current().id === pid && !isOnline(pid)) {
        game.autoMove(pid);
        broadcast();
      }
    }, AUTO_MOVE_MS);
  }

  const wss = new WebSocket.Server({ noServer: true });
  server.on('upgrade', (req, socket, head) => {
    if (!req.url.startsWith('/game/ws')) return; // not ours; leave it alone
    wss.handleUpgrade(req, socket, head, (ws) => wss.emit('connection', ws, req));
  });

  wss.on('connection', (ws) => {
    const s = { ws, role: null, pid: null };
    sockets.add(s);
    ws.isAlive = true;
    ws.on('pong', () => { ws.isAlive = true; });
    ws.on('message', (raw) => {
      try { handle(s, JSON.parse(String(raw))); }
      catch (e) { log('game: bad message: ' + e.message); }
    });
    ws.on('close', () => {
      sockets.delete(s);
      if (s.pid && !isOnline(s.pid)) { game.setConnected(s.pid, false); broadcast(); }
    });
  });

  // drop dead phone connections (phones going to sleep don't always close cleanly)
  const pinger = setInterval(() => {
    for (const s of sockets) {
      if (!s.ws.isAlive) { s.ws.terminate(); continue; }
      s.ws.isAlive = false;
      try { s.ws.ping(); } catch {}
    }
  }, 4000);
  pinger.unref();

  function reply(s, r) { if (r && r.ok === false) send(s.ws, { t: 'error', error: r.error }); }

  function handle(s, m) {
    if (!m || typeof m.t !== 'string') return;
    if (m.t === 'tv') { s.role = 'tv'; broadcast(); return; }

    if (m.t === 'join') {
      s.role = 'player';
      // Rejoin with the private token only: public ids are visible to every phone.
      let token = typeof m.token === 'string' ? m.token : null;
      let pid = token && tokens.has(token) && game.player(tokens.get(token)) ? tokens.get(token) : null;
      // Lost the token (other browser, cleared storage)? Same name takes back an away seat.
      if (!pid && m.name) {
        const want = String(m.name).trim().toLowerCase();
        const seat = game.players.find((p) => p.name.toLowerCase() === want && !isOnline(p.id));
        if (seat) {
          pid = seat.id;
          for (const [k, v] of tokens) if (v === pid) tokens.delete(k);
          token = crypto.randomBytes(16).toString('hex');
          tokens.set(token, pid);
        }
      }
      if (!pid) {
        if (!m.name) { send(s.ws, { t: 'need-name', state: { ...game.publicState(), joinUrl } }); return; }
        pid = crypto.randomBytes(6).toString('hex');
        token = crypto.randomBytes(16).toString('hex');
        const r = game.addPlayer(pid, m.name);
        if (!r.ok) { send(s.ws, { t: 'error', error: r.error, fatal: true }); return; }
        tokens.set(token, pid);
      } else if (m.name) game.rename(pid, m.name);
      s.pid = pid;
      game.setConnected(pid, true);
      send(s.ws, { t: 'you', pid, token });
      broadcast();
      return;
    }

    if (!s.pid || !game.player(s.pid)) return;
    const pid = s.pid;
    switch (m.t) {
      case 'start': reply(s, game.start(pid)); break;
      case 'play': reply(s, game.play(pid, String(m.cardId), m.color)); break;
      case 'draw': reply(s, game.draw(pid)); break;
      case 'keep': reply(s, game.keep(pid)); break;
      case 'lobby': reply(s, game.backToLobby(pid)); break;
      case 'restart': reply(s, game.restart(pid)); break;
      case 'rename':
        // anyone renames themselves; the host can rename anybody
        if (m.target && m.target !== pid) {
          if (pid !== game.hostId) { reply(s, { ok: false, error: 'Only the host can rename other players.' }); break; }
          game.rename(String(m.target), m.name);
        } else game.rename(pid, m.name);
        break;
      case 'hidden':
        // phone app went to the background (or came back): away players get skipped after 3 s
        s.hidden = !!m.hidden;
        game.player(pid).connected = isOnline(pid); // not setConnected: a quick app switch shouldn't move host
        break;
      case 'famo': {
        const r = game.famo(pid);
        if (r.ok) send(s.ws, { t: 'famo', result: r.result, msg: r.msg });
        else reply(s, r);
        if (r.result === 'cooldown' || r.result === 'grace' || r.result === 'already' || r.result === 'idle') return; // nothing changed
        break;
      }
      case 'move': reply(s, game.move(pid, String(m.target), Number(m.delta))); break;
      case 'host': reply(s, game.makeHost(pid, String(m.target))); break;
      case 'qr': reply(s, game.setJoinOpen(pid, !!m.open)); break;
      case 'music': reply(s, game.setMusic(pid, !!m.on)); break;
      case 'style': reply(s, game.setStyle(pid, String(m.kind), String(m.value))); break;
      case 'leave':
        game.removePlayer(pid);
        for (const [k, v] of tokens) if (v === pid) tokens.delete(k);
        s.pid = null;
        send(s.ws, { t: 'left' });
        break;
      case 'kick':
        if (pid === game.hostId && m.target !== pid) {
          game.removePlayer(String(m.target));
          for (const [k, v] of tokens) if (v === m.target) tokens.delete(k);
          for (const o of sockets) if (o.pid === m.target) { send(o.ws, { t: 'left' }); o.pid = null; }
        }
        break;
      default: return;
    }
    broadcast();
  }

  function serveFile(res, file) {
    const full = path.join(PUB, file);
    if (!full.startsWith(PUB)) { res.writeHead(403); return res.end(); }
    fs.readFile(full, (err, buf) => {
      if (err) { res.writeHead(404); return res.end('not found'); }
      res.writeHead(200, { 'Content-Type': TYPES[path.extname(full)] || 'application/octet-stream',
        'Cache-Control': 'no-cache' });
      res.end(buf);
    });
  }

  // Returns true if it handled the request.
  function handleHttp(req, res, p) {
    if (req.method !== 'GET') return false;
    if (p === '/play' || p === '/play/') { serveFile(res, 'play.html'); return true; }
    if (p === '/table' || p === '/table/') { serveFile(res, 'table.html'); return true; }
    if (p === '/game/ping') {
      res.writeHead(200, { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-cache' });
      res.end(JSON.stringify({ ok: true, game: 'famo' }));
      return true;
    }
    if (p === '/game/qr.svg') {
      if (!qrSvg) { res.writeHead(503); res.end(); return true; }
      res.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Cache-Control': 'no-cache' });
      res.end(qrSvg);
      return true;
    }
    if (p.startsWith('/game/') && /^(fonts\/)?[a-z0-9_-]+\.(js|css|svg|png|html|woff2)$/i.test(p.slice(6))) {
      serveFile(res, p.slice(6));
      return true;
    }
    return false;
  }

  log(`Famo!: phones join at ${joinUrl}, TV table at http://${hostIp}:${port}/table`);
  return { handleHttp, game, joinUrl };
}

module.exports = { attachGame };
