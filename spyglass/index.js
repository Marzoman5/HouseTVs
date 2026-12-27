'use strict';
// Spyglass game server: mounts onto the HouseTVs HTTP server next to Famo! (same port 3000).
//   GET  /spy                 phone page          GET /spyglass/table   TV page
//   GET  /spyglass/<file>     static assets       GET /spyglass/qr.svg  join QR code
//   GET  /spyglass/ping       health check (CORS open, for the TV loader)
//   WS   /spyglass/ws         live game channel
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const WebSocket = require('ws');
const QRCode = require('qrcode');
const { Spyglass } = require('./engine');

const PUB = path.join(__dirname, 'public');
const HOST_GRACE_MS = 20000; // host keeps the role this long after their phone drops
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.svg': 'image/svg+xml', '.png': 'image/png' };

function attachSpyglass(server, { hostIp, port, log = console.log }) {
  const joinUrl = `http://${hostIp}:${port}/spy`;
  const game = new Spyglass();
  const sockets = new Set();          // { ws, role: 'tv'|'player', pid, hidden }
  const tokens = new Map();           // private rejoin token -> public player id
  let qrSvg = null;
  QRCode.toString(joinUrl, { type: 'svg', margin: 1, errorCorrectionLevel: 'M',
    color: { dark: '#0d1530ff', light: '#ffffffff' } })
    .then((s) => { qrSvg = s; })
    .catch((e) => log('QR error: ' + e.message));

  function send(ws, msg) { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg)); }
  function isOnline(pid) {
    for (const s of sockets) if (s.pid === pid && !s.hidden && s.ws.readyState === WebSocket.OPEN) return true;
    return false;
  }
  function broadcast() {
    const pub = { ...game.publicState(), joinUrl };
    for (const s of sockets) {
      if (s.role === 'tv') send(s.ws, { t: 'state', state: pub });
      else if (s.role === 'player' && s.pid) send(s.ws, { t: 'state', state: pub, me: game.privateState(s.pid) });
    }
  }

  const wss = new WebSocket.Server({ noServer: true });
  server.on('upgrade', (req, socket, head) => {
    if (!req.url.startsWith('/spyglass/ws')) return; // not ours; leave it alone
    wss.handleUpgrade(req, socket, head, (ws) => wss.emit('connection', ws, req));
  });
  wss.on('connection', (ws) => {
    const s = { ws, role: null, pid: null, hidden: false };
    sockets.add(s);
    ws.isAlive = true;
    ws.on('pong', () => { ws.isAlive = true; });
    ws.on('message', (raw) => {
      try { handle(s, JSON.parse(String(raw))); } catch (e) { log('spyglass: bad message: ' + e.message); }
    });
    ws.on('close', () => {
      sockets.delete(s);
      if (s.pid && !isOnline(s.pid)) {
        const pid = s.pid;
        game.setConnected(pid, false);
        broadcast();
        if (game.isHost(pid)) setTimeout(() => { if (!isOnline(pid) && game.handOffHost()) broadcast(); }, HOST_GRACE_MS).unref();
      }
    });
  });
  const pinger = setInterval(() => {
    for (const s of sockets) {
      if (!s.ws.isAlive) { s.ws.terminate(); continue; }
      s.ws.isAlive = false;
      try { s.ws.ping(); } catch {}
    }
  }, 5000);
  pinger.unref();

  function reply(s, r) { if (r && r.ok === false) send(s.ws, { t: 'error', error: r.error }); }

  function handle(s, m) {
    if (!m || typeof m.t !== 'string') return;
    if (m.t === 'tv') { s.role = 'tv'; broadcast(); return; }

    if (m.t === 'join') {
      s.role = 'player';
      let token = typeof m.token === 'string' ? m.token : null;
      let pid = token && tokens.has(token) && game.player(tokens.get(token)) ? tokens.get(token) : null;
      // lost the token (other browser, cleared storage)? the same name takes back an away seat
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
        if (!m.name) { send(s.ws, { t: 'need-name' }); return; }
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
      case 'restart': reply(s, game.restart(pid)); break;
      case 'lobby': reply(s, game.backToLobby(pid)); break;
      case 'clue': reply(s, game.giveClue(pid, m.word, m.n)); break;
      case 'guess': reply(s, game.guess(pid, Number(m.idx))); break;
      case 'pass': reply(s, game.pass(pid)); break;
      case 'team': reply(s, game.setTeam(pid, String(m.target), String(m.team))); break;
      case 'cluegiver': reply(s, game.setClueGiver(pid, String(m.target))); break;
      case 'shuffle': reply(s, game.shuffleTeams(pid)); break;
      case 'music': reply(s, game.setMusic(pid, !!m.on)); break;
      case 'rename':
        if (m.target && m.target !== pid) {
          if (!game.isHost(pid)) { reply(s, { ok: false, error: 'Only the host can rename other players.' }); break; }
          game.rename(String(m.target), m.name);
        } else game.rename(pid, m.name);
        break;
      case 'hidden':
        s.hidden = !!m.hidden;
        game.player(pid).connected = isOnline(pid); // a quick app switch shouldn't move host
        break;
      case 'leave':
        game.removePlayer(pid);
        for (const [k, v] of tokens) if (v === pid) tokens.delete(k);
        s.pid = null;
        send(s.ws, { t: 'left' });
        break;
      case 'kick':
        if (game.isHost(pid) && m.target !== pid) {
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
      res.writeHead(200, { 'Content-Type': TYPES[path.extname(full)] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
      res.end(buf);
    });
  }

  function handleHttp(req, res, p) {
    if (req.method !== 'GET') return false;
    if (p === '/spy' || p === '/spy/') { serveFile(res, 'play.html'); return true; }
    if (p === '/spyglass/table' || p === '/spyglass/table/') { serveFile(res, 'table.html'); return true; }
    if (p === '/spyglass/ping') {
      res.writeHead(200, { 'Content-Type': 'application/json', 'Access-Control-Allow-Origin': '*', 'Cache-Control': 'no-cache' });
      res.end(JSON.stringify({ ok: true, game: 'spyglass' }));
      return true;
    }
    if (p === '/spyglass/qr.svg') {
      if (!qrSvg) { res.writeHead(503); res.end(); return true; }
      res.writeHead(200, { 'Content-Type': 'image/svg+xml', 'Cache-Control': 'no-cache' });
      res.end(qrSvg);
      return true;
    }
    if (p.startsWith('/spyglass/') && /^[a-z0-9_-]+\.(js|css|svg|png|html)$/i.test(p.slice(10))) {
      serveFile(res, p.slice(10));
      return true;
    }
    return false;
  }

  log(`Spyglass: phones join at ${joinUrl}, TV table at http://${hostIp}:${port}/spyglass/table`);
  return { handleHttp, game, joinUrl };
}

module.exports = { attachSpyglass };
