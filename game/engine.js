'use strict';
// Famo!, an original colour-and-number shedding card game.
// Pure game rules, no networking. The server is authoritative: hands never leave
// this module except to their owner.
//
// House rules (decided 2026-12-27, kept simple for family play):
//  - 108 cards: per colour one 0, two each of 1-9, Skip, Reverse, +2; plus 4 Wild, 4 Wild +4.
//  - 7 cards each. The first flipped card is always a number card.
//  - Match colour, number or symbol. Wilds can be played any time (no +4 challenge).
//  - No stacking: +2 / +4 make the next player draw and lose their turn.
//  - Reverse with 2 players acts as Skip.
//  - On your turn you may draw 1 card. If it can be played you may play it or keep it;
//    if it can't, your turn ends.
//  - First to empty their hand wins the round; wins are tallied across rounds.
//
// The FAMO! button (Antonio's rules, 2026-12-27):
//  - Get down to one card and you must hit FAMO! before anyone else does.
//    You may also hit it on your turn with 2 cards and a playable card ("ready").
//  - If someone else hits it first, you draw CATCH_PENALTY.
//  - Hitting it when nobody has an uncalled last card costs the presser FALSE_PENALTY,
//    EXCEPT within GRACE_MS of someone reaching one card: then extra presses are ignored,
//    so everyone mashing the button at once doesn't punish the whole table.
//  - Each phone can press it once every COOLDOWN_MS, so it can't be spammed.
//  - The host can reorder seats and reopen the QR so new players can join mid-game.

const COLORS = ['red', 'yellow', 'green', 'blue'];
const MAX_PLAYERS = 10;
const HAND_SIZE = 7;
const GRACE_MS = 10000;
const COOLDOWN_MS = 3000;
const CATCH_PENALTY = 1;
const FALSE_PENALTY = 1;
const MOVES_KEPT = 5;

function buildDeck() {
  const deck = [];
  let n = 0;
  const add = (color, value) => deck.push({ id: 'c' + (n++), color, value });
  for (const c of COLORS) {
    add(c, '0');
    for (let v = 1; v <= 9; v++) { add(c, String(v)); add(c, String(v)); }
    for (const a of ['skip', 'reverse', 'draw2']) { add(c, a); add(c, a); }
  }
  for (let i = 0; i < 4; i++) { add('wild', 'wild'); add('wild', 'wild4'); }
  return deck;
}

function shuffle(a, rnd = Math.random) {
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

const isNumber = (card) => /^[0-9]$/.test(card.value);

const TRACKS = ['party', 'chill', 'disco', 'arcade', 'jazz'];
const THEMES = ['classic', 'royal', 'casino', 'midnight', 'beach'];
function pickOther(list, current, rnd) {
  const opts = list.filter((x) => x !== current);
  return opts[Math.floor((rnd ? rnd() : Math.random()) * opts.length)];
}

class Game {
  constructor(opts = {}) {
    this.rnd = opts.random || Math.random;
    this.players = [];        // seat order
    this.phase = 'lobby';     // lobby | playing | over
    this.hostId = null;
    this.drawPile = [];
    this.discard = [];
    this.color = null;        // active colour (differs from top card after a wild)
    this.turn = 0;            // index into players
    this.dir = 1;
    this.drawn = null;        // { pid, cardId } after a draw that can be played
    this.winner = null;
    this.round = 0;
    this.event = null;        // last thing that happened, for TV animations
    this.seq = 0;
    this.moves = [];          // last few moves, newest first, for the phones
    this.joinOpen = false;    // host reopened the QR during a round
    this.music = true;
    // look and sound: the host picks one, or 'random' rolls a new one every round
    this.trackPick = 'random'; this.themePick = 'random';
    this.track = pickOther(TRACKS, null, this.rnd); this.theme = pickOther(THEMES, null, this.rnd);
    this.lastOneAt = -Infinity; // when someone last got down to one card
  }

  // ---- players ------------------------------------------------------------
  player(pid) { return this.players.find((p) => p.id === pid) || null; }

  addPlayer(pid, name) {
    if (this.phase !== 'lobby' && !this.joinOpen) return { ok: false, error: 'A round is on. Ask the host to tap "Add a player".' };
    if (this.players.length >= MAX_PLAYERS) return { ok: false, error: 'The table is full (10 players).' };
    const p = { id: pid, name: cleanName(name), hand: [], connected: true, wins: 0,
      called: false, preCalled: false, oneAt: null, lastFamoAt: -Infinity };
    this.players.push(p);
    if (!this.hostId) this.hostId = pid;
    if (this.phase === 'playing') {
      this.giveCards(p, HAND_SIZE);
      this.joinOpen = false;  // one join per tap keeps the QR from lingering over the table
      this.log({ pid, kind: 'joined' });
    }
    this.emit('join', { pid, midGame: this.phase === 'playing' });
    return { ok: true, player: p };
  }

  rename(pid, name) {
    const p = this.player(pid);
    if (p) p.name = cleanName(name);
  }

  removePlayer(pid) {
    const i = this.players.findIndex((p) => p.id === pid);
    if (i < 0) return;
    const [p] = this.players.splice(i, 1);
    if (this.phase === 'playing') {
      this.drawPile.unshift(...p.hand);         // their cards go to the bottom of the pile
      if (this.drawn && this.drawn.pid === pid) this.drawn = null;
      const n = this.players.length;
      if (i < this.turn) this.turn--;
      else if (i === this.turn && this.dir === -1) this.turn = i - 1; // pass play to the previous seat
      if (n) this.turn = ((this.turn % n) + n) % n;
      if (this.players.length < 2) {
        this.phase = 'over';
        this.joinOpen = false;
        this.winner = this.players[0] ? this.players[0].id : null;
        if (this.players[0]) this.players[0].wins++;
        this.emit('win', { pid: this.winner, reason: 'others-left' });
      }
    }
    if (this.hostId === pid) this.hostId = this.players[0] ? this.players[0].id : null;
    this.emit('leave', { name: p.name });
  }

  setConnected(pid, on) {
    const p = this.player(pid);
    if (p) p.connected = on;
    const host = this.player(this.hostId);
    if (on === false && host && host.id === pid) {
      const other = this.players.find((q) => q.connected);
      if (other) this.hostId = other.id;
    }
    if (on && !this.player(this.hostId)) this.hostId = pid;
  }

  // Host moves a seat one place earlier (-1) or later (+1). Works in the lobby and mid-round.
  move(pid, target, delta) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can change the order.' };
    const i = this.players.findIndex((p) => p.id === target);
    const j = i + (delta < 0 ? -1 : 1);
    if (i < 0 || j < 0 || j >= this.players.length) return { ok: true };
    const cur = this.current();
    [this.players[i], this.players[j]] = [this.players[j], this.players[i]];
    if (cur) this.turn = this.players.indexOf(cur);
    this.emit('order', {});
    return { ok: true };
  }

  makeHost(pid, target) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can do that.' };
    if (this.player(target)) this.hostId = target;
    return { ok: true };
  }

  setJoinOpen(pid, on) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can add players.' };
    this.joinOpen = !!on && this.phase !== 'lobby';
    this.emit(this.joinOpen ? 'qr-open' : 'qr-close', {});
    return { ok: true };
  }

  // kind: 'track' or 'theme'; value: one of TRACKS/THEMES or 'random'
  setStyle(pid, kind, value) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can change that.' };
    const list = kind === 'track' ? TRACKS : kind === 'theme' ? THEMES : null;
    if (!list || (value !== 'random' && list.indexOf(value) < 0)) return { ok: false, error: 'Unknown choice.' };
    this[kind + 'Pick'] = value;
    this[kind] = value === 'random' ? pickOther(list, this[kind], this.rnd) : value;
    if (kind === 'track') this.music = true;
    return { ok: true };
  }

  setMusic(pid, on) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can change the music.' };
    this.music = !!on;
    return { ok: true };
  }

  // ---- round flow -----------------------------------------------------------
  start(pid) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can start.' };
    if (this.phase === 'playing') return { ok: false, error: 'Already playing.' };
    if (this.players.length < 2) return { ok: false, error: 'Need at least 2 players.' };
    this.round++;
    this.phase = 'playing';
    if (this.trackPick === 'random' && this.round > 1) this.track = pickOther(TRACKS, this.track, this.rnd);
    if (this.themePick === 'random' && this.round > 1) this.theme = pickOther(THEMES, this.theme, this.rnd);
    this.winner = null;
    this.drawn = null;
    this.dir = 1;
    this.joinOpen = false;
    this.moves = [];
    this.lastOneAt = -Infinity;
    this.drawPile = shuffle(buildDeck(), this.rnd);
    this.discard = [];
    for (const p of this.players) { p.hand = []; p.called = false; p.preCalled = false; p.oneAt = null; }
    for (let k = 0; k < HAND_SIZE; k++) for (const p of this.players) p.hand.push(this.drawPile.pop());
    let first;
    for (;;) {
      first = this.drawPile.pop();
      if (isNumber(first)) break;
      this.drawPile.unshift(first);
    }
    this.discard.push(first);
    this.color = first.color;
    // seat 1 starts round 1, then the start moves one seat each round
    this.turn = (this.round - 1) % this.players.length;
    this.emit('start', { pid: this.current().id });
    return { ok: true };
  }

  // Host: throw away the current round and deal a fresh one right now.
  restart(pid) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can restart.' };
    if (this.phase === 'lobby') return this.start(pid);
    this.phase = 'over';
    this.round = Math.max(0, this.round);
    return this.start(pid);
  }

  backToLobby(pid) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can do that.' };
    if (this.phase === 'lobby') return { ok: true };
    this.phase = 'lobby';
    for (const p of this.players) p.hand = [];
    this.discard = [];
    this.drawPile = [];
    this.moves = [];
    this.emit('lobby', {});
    return { ok: true };
  }

  current() { return this.players[this.turn] || null; }
  top() { return this.discard[this.discard.length - 1] || null; }

  nextIndex(from = this.turn, steps = 1) {
    const n = this.players.length;
    return (((from + this.dir * steps) % n) + n) % n;
  }

  canPlay(card) {
    const top = this.top();
    if (!top) return false;
    if (card.color === 'wild') return true;
    return card.color === this.color || card.value === top.value;
  }

  playable(pid) {
    const p = this.player(pid);
    if (!p || this.phase !== 'playing' || this.current() !== p) return [];
    if (this.drawn && this.drawn.pid === pid) {
      const c = p.hand.find((x) => x.id === this.drawn.cardId);
      return c && this.canPlay(c) ? [c.id] : [];
    }
    return p.hand.filter((c) => this.canPlay(c)).map((c) => c.id);
  }

  takeFromPile() {
    if (this.drawPile.length === 0) {
      const top = this.discard.pop();
      this.drawPile = shuffle(this.discard, this.rnd);
      this.discard = top ? [top] : [];
      if (this.drawPile.length) this.emit('reshuffle', {});
    }
    return this.drawPile.pop() || null;
  }

  giveCards(p, n) {
    let got = 0;
    for (let i = 0; i < n; i++) {
      const c = this.takeFromPile();
      if (!c) break;
      p.hand.push(c);
      got++;
    }
    if (p.hand.length > 1) { p.called = false; p.oneAt = null; }
    return got;
  }

  log(m) {
    this.moves.unshift({ seq: this.seq + 1, ...m });
    if (this.moves.length > MOVES_KEPT) this.moves.length = MOVES_KEPT;
  }

  play(pid, cardId, chosenColor, now = Date.now()) {
    if (this.phase !== 'playing') return { ok: false, error: 'Not playing.' };
    const p = this.current();
    if (!p || p.id !== pid) return { ok: false, error: "It's not your turn." };
    if (this.drawn && this.drawn.pid === pid && this.drawn.cardId !== cardId) {
      return { ok: false, error: 'After drawing you can only play the card you drew.' };
    }
    const idx = p.hand.findIndex((c) => c.id === cardId);
    if (idx < 0) return { ok: false, error: "You don't have that card." };
    const card = p.hand[idx];
    if (!this.canPlay(card)) return { ok: false, error: "That card doesn't match." };
    if (card.color === 'wild' && !COLORS.includes(chosenColor)) return { ok: false, error: 'Pick a colour.' };

    p.hand.splice(idx, 1);
    this.discard.push(card);
    this.color = card.color === 'wild' ? chosenColor : card.color;
    this.drawn = null;
    const preCalled = p.preCalled;
    p.preCalled = false;

    const base = { pid, card, color: this.color };
    if (p.hand.length === 0) {
      this.phase = 'over';
      this.joinOpen = false;
      this.winner = pid;
      p.wins++;
      if (card.value === 'draw2' || card.value === 'wild4') {
        const victim = this.players[this.nextIndex()];
        this.giveCards(victim, card.value === 'draw2' ? 2 : 4);
      }
      this.log({ pid, kind: 'play', card, color: this.color, won: true });
      this.emit('win', { ...base, reason: 'empty-hand' });
      return { ok: true };
    }

    const n = this.players.length;
    let ev = 'play';
    let target = null;
    let drew = 0;
    if (card.value === 'skip') {
      target = this.players[this.nextIndex()];
      this.turn = this.nextIndex(this.turn, 2);
      ev = 'skip';
    } else if (card.value === 'reverse') {
      this.dir = -this.dir;
      if (n === 2) { target = this.players[this.nextIndex()]; this.turn = this.nextIndex(this.turn, 2); }
      else this.turn = this.nextIndex();
      ev = 'reverse';
    } else if (card.value === 'draw2' || card.value === 'wild4') {
      target = this.players[this.nextIndex()];
      drew = this.giveCards(target, card.value === 'draw2' ? 2 : 4);
      this.turn = this.nextIndex(this.turn, 2);
      ev = card.value;
    } else {
      this.turn = this.nextIndex();
      if (card.color === 'wild') ev = 'wild';
    }
    const extra = { ...base, target: target ? target.id : null, drew, next: this.current().id };
    if (p.hand.length === 1) {
      p.oneAt = now;
      this.lastOneAt = now;
      p.called = !!preCalled;
      extra.lastCard = true;
      extra.called = p.called;
    }
    this.log({ pid, kind: 'play', card, color: this.color, target: extra.target, drew, called: extra.called });
    this.emit(ev, extra);
    return { ok: true };
  }

  draw(pid) {
    if (this.phase !== 'playing') return { ok: false, error: 'Not playing.' };
    const p = this.current();
    if (!p || p.id !== pid) return { ok: false, error: "It's not your turn." };
    if (this.drawn && this.drawn.pid === pid) return { ok: false, error: 'You already drew. Play it or keep it.' };
    p.preCalled = false;
    const c = this.takeFromPile();
    if (!c) {
      this.turn = this.nextIndex();
      this.log({ pid, kind: 'pass' });
      this.emit('pass', { pid, next: this.current().id });
      return { ok: true };
    }
    p.hand.push(c);
    p.called = false; p.oneAt = null;
    this.log({ pid, kind: 'draw' });
    if (this.canPlay(c)) {
      this.drawn = { pid, cardId: c.id };
      this.emit('draw', { pid, canPlay: true });
    } else {
      this.turn = this.nextIndex();
      this.emit('draw', { pid, canPlay: false, next: this.current().id });
    }
    return { ok: true, card: c };
  }

  keep(pid) {
    if (!this.drawn || this.drawn.pid !== pid) return { ok: false, error: 'Nothing to keep.' };
    this.drawn = null;
    this.turn = this.nextIndex();
    this.log({ pid, kind: 'pass' });
    this.emit('pass', { pid, next: this.current().id });
    return { ok: true };
  }

  // The FAMO! button. Returns { ok, result, msg } for the presser's phone.
  famo(pid, now = Date.now()) {
    const p = this.player(pid);
    if (!p) return { ok: false, error: 'Not at the table.' };
    if (this.phase !== 'playing') return { ok: true, result: 'idle', msg: 'Save it for the game!' };
    if (now - p.lastFamoAt < COOLDOWN_MS) {
      return { ok: true, result: 'cooldown', msg: 'Easy! One FAMO every 3 seconds.' };
    }
    p.lastFamoAt = now;

    // 1) Calling your own last card
    if (p.hand.length === 1 && !p.called) {
      p.called = true;
      this.log({ pid, kind: 'famo' });
      this.emit('famo-call', { pid });
      return { ok: true, result: 'called', msg: 'FAMO! You called it in time.' };
    }
    if (p.hand.length === 1 && p.called) return { ok: true, result: 'already', msg: 'You already called FAMO!' };
    // 2) Calling it early: your turn, 2 cards, and one of them can be played
    if (p.hand.length === 2 && this.current() === p && this.playable(pid).length && !this.drawn) {
      p.preCalled = true;
      this.emit('famo-ready', { pid });
      return { ok: true, result: 'ready', msg: 'FAMO ready! Now play your card.' };
    }
    // 3) Catching someone who forgot (the most recent one)
    let target = null;
    for (const q of this.players) {
      if (q !== p && q.hand.length === 1 && !q.called && (!target || q.oneAt > target.oneAt)) target = q;
    }
    if (target) {
      const drew = this.giveCards(target, CATCH_PENALTY);
      target.called = false;
      this.log({ pid, kind: 'catch', target: target.id, drew });
      this.emit('famo-catch', { pid, target: target.id, drew });
      return { ok: true, result: 'caught', msg: 'Caught ' + target.name + '! They draw ' + drew + '.' };
    }
    // 4) Grace period after someone got to one card: free presses
    if (now - this.lastOneAt < GRACE_MS) {
      return { ok: true, result: 'grace', msg: 'Too slow, it was already settled.' };
    }
    // 5) False alarm
    const drew = this.giveCards(p, FALSE_PENALTY);
    this.log({ pid, kind: 'false', drew });
    this.emit('famo-false', { pid, drew });
    return { ok: true, result: 'false', msg: 'Nobody had one card! You draw ' + drew + '.' };
  }

  // A disconnected player's turn is taken for them so the table doesn't stall.
  autoMove(pid) {
    const p = this.current();
    if (!p || p.id !== pid || this.phase !== 'playing') return;
    if (this.drawn && this.drawn.pid === pid) return this.keep(pid);
    const r = this.draw(pid);
    if (r.ok && this.drawn && this.drawn.pid === pid) this.keep(pid);
  }

  emit(type, data) {
    this.seq++;
    this.event = { seq: this.seq, type, ...data };
  }

  // ---- views ------------------------------------------------------------------
  publicState(now = Date.now()) {
    const cur = this.current();
    return {
      phase: this.phase,
      round: this.round,
      hostId: this.hostId,
      players: this.players.map((p) => ({
        id: p.id, name: p.name, count: p.hand.length, connected: p.connected, wins: p.wins,
        called: p.hand.length === 1 && p.called,
      })),
      turn: this.phase === 'playing' && cur ? cur.id : null,
      dir: this.dir,
      top: this.top(),
      color: this.color,
      pile: this.drawPile.length,
      winner: this.winner,
      event: this.event,
      moves: this.moves,
      joinOpen: this.joinOpen,
      music: this.music,
      track: this.track, theme: this.theme, trackPick: this.trackPick, themePick: this.themePick,
      graceLeft: Math.max(0, Math.round(GRACE_MS - (now - this.lastOneAt))),
    };
  }

  privateState(pid, now = Date.now()) {
    const p = this.player(pid);
    if (!p) return null;
    return {
      pid,
      hand: sortHand(p.hand),
      playable: this.playable(pid),
      drawnCardId: this.drawn && this.drawn.pid === pid ? this.drawn.cardId : null,
      isHost: this.hostId === pid,
      called: p.called,
      preCalled: p.preCalled,
      famoCooldown: Math.max(0, Math.round(COOLDOWN_MS - (now - p.lastFamoAt))),
    };
  }
}

function cleanName(name) {
  const s = String(name || '').replace(/[\u0000-\u001f<>]/g, '').trim().slice(0, 14);
  return s || 'Player';
}

const ORDER = { red: 0, yellow: 1, green: 2, blue: 3, wild: 4 };
const VORDER = (v) => (/^[0-9]$/.test(v) ? Number(v) : { skip: 10, reverse: 11, draw2: 12, wild: 13, wild4: 14 }[v]);
function sortHand(h) {
  return h.slice().sort((a, b) => ORDER[a.color] - ORDER[b.color] || VORDER(a.value) - VORDER(b.value));
}

module.exports = { TRACKS, THEMES, Game, buildDeck, COLORS, MAX_PLAYERS, GRACE_MS, COOLDOWN_MS };
