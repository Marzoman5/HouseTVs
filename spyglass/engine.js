'use strict';
// Spyglass rules. Server-authoritative: only clue-givers ever receive the key.
//
// Two teams, Ember ('a') and Tide ('b'). 25 words on the table. The starting team owns 9,
// the other 8, 7 are bystanders and 1 is the trap. Each team has one clue-giver who sees
// the key on their phone and sends a one-word clue plus a number. Their teammates then
// reveal words: their own word lets them keep going (up to number + 1, or no limit for 0);
// a bystander or the other team's word ends the turn; the trap loses the game at once.
// First team to reveal all its words wins.
// Teams can be any size from 2 up (2v3, 3v5...). With everyone on ONE team it is a team-up game
// against a "shadow" team that turns over one of its own words after each of your turns.
const WORDS = require('./words');

const TEAMS = ['a', 'b'];
const SIZE = 25, FIRST = 9, SECOND = 8, TRAPS = 1;
const MAX_PLAYERS = 16;
const LOG_KEPT = 8;

function cleanName(s) { return String(s || '').replace(/[\u0000-\u001f<>]/g, '').trim().slice(0, 14) || 'Player'; }
function other(t) { return t === 'a' ? 'b' : 'a'; }
function shuffle(a, rnd) {
  for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

class Spyglass {
  constructor(opts = {}) {
    this.rnd = opts.random || Math.random;
    this.players = [];       // { id, name, team, clue (bool), connected }
    this.hostId = null;
    this.phase = 'lobby';    // lobby | playing | over
    this.round = 0;
    this.board = [];         // { w, kind: 'a'|'b'|'n'|'x', up: bool, by }
    this.turn = null;        // 'a' | 'b'
    this.step = null;        // 'clue' | 'guess'
    this.clue = null;        // { word, n }
    this.left = 0;           // guesses left this turn (Infinity for 0-clues)
    this.winner = null;
    this.why = null;         // 'words' | 'trap'
    this.log = [];
    this.seq = 0;
    this.event = null;
    this.music = true;
  }

  player(id) { return this.players.find((p) => p.id === id); }
  teamOf(t) { return this.players.filter((p) => p.team === t); }
  clueGiver(t) { return this.players.find((p) => p.team === t && p.clue); }
  emit(type, data) { this.seq++; this.event = { seq: this.seq, type, ...data }; }

  // ---- seats ----------------------------------------------------------------
  addPlayer(id, name) {
    if (this.players.length >= MAX_PLAYERS) return { ok: false, error: 'The table is full.' };
    const na = this.teamOf('a').length, nb = this.teamOf('b').length;
    const team = na <= nb ? 'a' : 'b';
    const p = { id, name: cleanName(name), team, clue: false, connected: true };
    // a team's first player holds the clues until the host changes it
    if (!this.clueGiver(team)) p.clue = true;
    this.players.push(p);
    if (!this.hostId) this.hostId = id;
    this.emit('join', { pid: id, team });
    return { ok: true };
  }

  rename(id, name) { const p = this.player(id); if (p) p.name = cleanName(name); }

  removePlayer(id) {
    const i = this.players.findIndex((p) => p.id === id);
    if (i < 0) return;
    const [p] = this.players.splice(i, 1);
    if (p.clue) { const next = this.teamOf(p.team)[0]; if (next) next.clue = true; }
    if (this.hostId === id) { const h = this.players.find((q) => q.connected) || this.players[0]; this.hostId = h ? h.id : null; }
    this.emit('leave', { pid: id });
  }

  setConnected(id, on) {
    const p = this.player(id);
    if (p) p.connected = on;
    if (on && !this.player(this.hostId)) this.hostId = id;
  }
  // called by the server once the host has been offline a while (a reload or app switch shouldn't cost host)
  handOffHost() {
    const host = this.player(this.hostId);
    if (host && host.connected) return false;
    const o = this.players.find((q) => q.connected);
    if (!o) return false;
    this.hostId = o.id;
    return true;
  }

  // ---- host controls ------------------------------------------------------------
  isHost(pid) { return pid === this.hostId; }

  // Before a round anyone can switch their own team; the host can move anyone, any time.
  setTeam(pid, target, team) {
    const self = pid === target && this.phase !== 'playing';
    if (!this.isHost(pid) && !self) return { ok: false, error: this.phase === 'playing' ? 'Teams are set until the round ends.' : 'Only the host can move other players.' };
    const p = this.player(target);
    if (!p || TEAMS.indexOf(team) < 0) return { ok: false, error: 'No such player.' };
    if (p.team === team) return { ok: true };
    const was = p.team;
    p.team = team; p.clue = false;
    if (!this.clueGiver(team)) p.clue = true;
    if (!this.clueGiver(was)) { const n = this.teamOf(was)[0]; if (n) n.clue = true; }
    this.emit('teams', {});
    return { ok: true };
  }

  // Before a round anyone can take the clue-giver job for their own team.
  setClueGiver(pid, target) {
    const self = pid === target && this.phase !== 'playing';
    if (!this.isHost(pid) && !self) return { ok: false, error: this.phase === 'playing' ? 'Clue-givers are set until the round ends.' : 'Only the host can pick for someone else.' };
    const p = this.player(target);
    if (!p) return { ok: false, error: 'No such player.' };
    for (const q of this.teamOf(p.team)) q.clue = false;
    p.clue = true;
    this.emit('teams', {});
    return { ok: true };
  }

  shuffleTeams(pid) {
    if (!this.isHost(pid)) return { ok: false, error: 'Only the host can shuffle teams.' };
    if (this.phase === 'playing') return { ok: false, error: 'Finish or end the game first.' };
    const order = shuffle(this.players.slice(), this.rnd);
    order.forEach((p, i) => { p.team = TEAMS[i % 2]; p.clue = false; });
    for (const t of TEAMS) { const first = this.teamOf(t).find((p) => order.indexOf(p) >= 0); if (first) first.clue = true; }
    this.emit('teams', {});
    return { ok: true };
  }

  setMusic(pid, on) {
    if (!this.isHost(pid)) return { ok: false, error: 'Only the host can change the music.' };
    this.music = !!on;
    return { ok: true };
  }

  // ---- game flow --------------------------------------------------------------------
  canStart() {
    const na = this.teamOf('a').length, nb = this.teamOf('b').length;
    if (na + nb < 2) return 'Need at least 2 players.';
    for (const t of TEAMS) {
      const n = this.teamOf(t).length;
      if (n === 1) return 'A team of one has nobody to give clues to. Move them, or put everyone on one team to play together.';
      if (n >= 2 && !this.clueGiver(t)) return 'Each team needs a clue-giver.';
    }
    return null;
  }
  // everyone on one team: the empty team is the shadow
  shadowTeam() {
    if (!this.teamOf('a').length) return 'a';
    if (!this.teamOf('b').length) return 'b';
    return null;
  }

  start(pid) {
    if (!this.isHost(pid)) return { ok: false, error: 'Only the host can start.' };
    const why = this.canStart();
    if (why) return { ok: false, error: why };
    this.round++;
    this.phase = 'playing';
    this.shadow = this.shadowTeam();
    // teams take turns going first; against the shadow your team always starts (with 9 words)
    const first = this.shadow ? other(this.shadow) : (this.round % 2 === 1 ? 'a' : 'b');
    const words = shuffle(WORDS.slice(), this.rnd).slice(0, SIZE);
    const kinds = [];
    for (let i = 0; i < FIRST; i++) kinds.push(first);
    for (let i = 0; i < SECOND; i++) kinds.push(other(first));
    for (let i = 0; i < TRAPS; i++) kinds.push('x');
    while (kinds.length < SIZE) kinds.push('n');
    shuffle(kinds, this.rnd);
    this.board = words.map((w, i) => ({ w, kind: kinds[i], up: false, by: null }));
    this.first = first;
    this.turn = first;
    this.step = 'clue';
    this.clue = null;
    this.left = 0;
    this.winner = null;
    this.why = null;
    this.log = [];
    this.emit('start', { team: first });
    return { ok: true };
  }

  giveClue(pid, word, n) {
    const p = this.player(pid);
    if (this.phase !== 'playing') return { ok: false, error: 'No game running.' };
    if (!p || !p.clue || p.team !== this.turn) return { ok: false, error: 'It is not your turn to give a clue.' };
    if (this.step !== 'clue') return { ok: false, error: 'Your team is guessing.' };
    word = String(word || '').trim().replace(/\s+/g, ' ');
    if (!/^[\p{L}\p{N}'-]{1,24}$/u.test(word)) return { ok: false, error: 'One word only (no spaces).' };
    const low = word.toLowerCase();
    if (this.board.some((c) => !c.up && c.w.toLowerCase() === low)) return { ok: false, error: 'That word is on the table!' };
    n = Math.max(0, Math.min(9, Math.floor(Number(n) || 0)));
    this.clue = { word: word.toUpperCase(), n };
    this.step = 'guess';
    this.left = n === 0 ? Infinity : n + 1;
    this.addLog({ kind: 'clue', team: this.turn, pid, word: this.clue.word, n });
    this.emit('clue', { team: this.turn, pid, word: this.clue.word, n });
    return { ok: true };
  }

  guess(pid, idx) {
    const p = this.player(pid);
    if (this.phase !== 'playing') return { ok: false, error: 'No game running.' };
    if (!p || p.team !== this.turn || p.clue) return { ok: false, error: 'Only your team\u2019s guessers can pick now.' };
    if (this.step !== 'guess') return { ok: false, error: 'Wait for the clue.' };
    const c = this.board[idx];
    if (!c || c.up) return { ok: false, error: 'Pick a hidden word.' };
    c.up = true; c.by = pid;
    const team = this.turn;
    let result;
    if (c.kind === 'x') {
      result = 'trap';
      this.finish(other(team), 'trap');
    } else if (c.kind === team) {
      result = 'right';
      if (this.remaining(team) === 0) this.finish(team, 'words');
      else { this.left--; if (this.left <= 0) this.endTurn(); }
    } else if (c.kind === 'n') {
      result = 'bystander';
      this.endTurn();
    } else {
      result = 'enemy';
      if (this.remaining(c.kind) === 0) this.finish(c.kind, 'words');
      else this.endTurn();
    }
    this.addLog({ kind: 'reveal', team, pid, word: c.w, card: c.kind, result });
    if (this.log.length > 1 && this.log[1].result === 'shadow' && this.shadowIdx != null) {
      // keep the newest-first order: our reveal, then the shadow's answer after it
      const sh = this.log.splice(1, 1)[0]; this.log.unshift(sh);
    }
    this.emit('reveal', { team, pid, idx, card: c.kind, result, winner: this.winner, shadowIdx: this.shadowIdx });
    this.shadowIdx = null;
    return { ok: true, result };
  }

  pass(pid) {
    const p = this.player(pid);
    if (this.phase !== 'playing' || this.step !== 'guess') return { ok: false, error: 'Nothing to pass.' };
    if (!p || p.team !== this.turn || p.clue) return { ok: false, error: 'Only your team\u2019s guessers can end the turn.' };
    this.addLog({ kind: 'pass', team: this.turn, pid });
    const team = this.turn;
    this.endTurn();
    this.emit('pass', { team, pid, shadowIdx: this.shadowIdx });
    this.shadowIdx = null;
    return { ok: true };
  }

  endTurn() {
    this.turn = other(this.turn); this.step = 'clue'; this.clue = null; this.left = 0;
    if (this.shadow && this.turn === this.shadow && this.phase === 'playing') this.shadowMove();
  }

  // the shadow team turns over one of its own words, then it's your turn again
  shadowMove() {
    const t = this.shadow;
    const hidden = this.board.map((c, i) => (c.kind === t && !c.up ? i : -1)).filter((i) => i >= 0);
    if (hidden.length) {
      const idx = hidden[Math.floor(this.rnd() * hidden.length)];
      const c = this.board[idx];
      c.up = true; c.by = 'shadow';
      this.addLog({ kind: 'reveal', team: t, pid: 'shadow', word: c.w, card: t, result: 'shadow' });
      this.shadowIdx = idx;
    }
    if (this.remaining(t) === 0) { this.finish(t, 'words'); return; }
    this.turn = other(t);
  }

  finish(team, why) {
    this.phase = 'over';
    this.winner = team;
    this.why = why;
    this.step = null;
    for (const c of this.board) c.shown = true;
  }

  remaining(t) { return this.board.filter((c) => c.kind === t && !c.up).length; }

  // Host: new board right now with the same teams (clue-givers move on to the next player).
  restart(pid) {
    if (!this.isHost(pid)) return { ok: false, error: 'Only the host can do that.' };
    if (this.round > 0) this.rotateClueGivers();
    this.phase = 'over';
    return this.start(pid);
  }

  // Each team's clue-giver job passes to the next player on that team.
  rotateClueGivers() {
    for (const t of TEAMS) {
      const m = this.teamOf(t);
      if (m.length < 2) continue;
      const i = m.findIndex((p) => p.clue);
      for (const p of m) p.clue = false;
      m[(i + 1) % m.length].clue = true;
    }
  }

  // Host: back to the teams screen for the next round. After a game the clue-givers rotate,
  // then anyone can still switch team or take the clue job before the host starts.
  backToLobby(pid) {
    if (!this.isHost(pid)) return { ok: false, error: 'Only the host can do that.' };
    if (this.phase !== 'lobby' && this.round > 0) this.rotateClueGivers();
    this.phase = 'lobby';
    this.board = []; this.turn = null; this.step = null; this.clue = null; this.winner = null; this.log = [];
    this.emit('lobby', {});
    return { ok: true };
  }

  addLog(entry) {
    this.log.unshift(entry);
    if (this.log.length > LOG_KEPT) this.log.length = LOG_KEPT;
  }

  // ---- views ------------------------------------------------------------------------
  publicState() {
    const over = this.phase === 'over';
    return {
      phase: this.phase,
      round: this.round,
      hostId: this.hostId,
      players: this.players.map((p) => ({ id: p.id, name: p.name, team: p.team, clue: p.clue, connected: p.connected })),
      board: this.board.map((c) => ({ w: c.w, up: c.up, kind: c.up || over ? c.kind : null, by: c.by })),
      first: this.first || null,
      shadow: this.phase === 'lobby' ? this.shadowTeam() : (this.shadow || null),
      turn: this.turn,
      step: this.step,
      clue: this.clue,
      left: this.left === Infinity ? -1 : this.left,
      remaining: { a: this.remaining('a'), b: this.remaining('b') },
      winner: this.winner,
      why: this.why,
      log: this.log,
      music: this.music,
      event: this.event,
      canStart: this.canStart(),
    };
  }

  privateState(pid) {
    const p = this.player(pid);
    if (!p) return null;
    return {
      id: p.id,
      team: p.team,
      clue: p.clue,
      isHost: pid === this.hostId,
      // only clue-givers get the key while the game runs
      key: p.clue && this.phase === 'playing' ? this.board.map((c) => c.kind) : null,
    };
  }
}

module.exports = { Spyglass, TEAMS, SIZE, MAX_PLAYERS };
