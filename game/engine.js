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
//  - "Last card" is announced automatically, no penalty to remember.
//  - First to empty their hand wins the round; wins are tallied across rounds.

const COLORS = ['red', 'yellow', 'green', 'blue'];
const MAX_PLAYERS = 10;
const HAND_SIZE = 7;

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

class Game {
  constructor(opts = {}) {
    this.rnd = opts.random || Math.random;
    this.players = [];        // seat order = join order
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
  }

  // ---- players ------------------------------------------------------------
  player(pid) { return this.players.find((p) => p.id === pid) || null; }

  addPlayer(pid, name) {
    if (this.phase !== 'lobby') return { ok: false, error: 'A game is in progress. Wait for the next round.' };
    if (this.players.length >= MAX_PLAYERS) return { ok: false, error: 'The table is full (10 players).' };
    const p = { id: pid, name: cleanName(name), hand: [], connected: true, wins: 0, lastCardSaid: false };
    this.players.push(p);
    if (!this.hostId) this.hostId = pid;
    this.emit('join', { pid });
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
    // keep a connected host when possible
    const host = this.player(this.hostId);
    if (on === false && host && host.id === pid) {
      const other = this.players.find((q) => q.connected);
      if (other) this.hostId = other.id;
    }
    if (on && !this.player(this.hostId)) this.hostId = pid;
  }

  // ---- round flow -----------------------------------------------------------
  start(pid) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can start.' };
    if (this.phase === 'playing') return { ok: false, error: 'Already playing.' };
    if (this.players.length < 2) return { ok: false, error: 'Need at least 2 players.' };
    this.round++;
    this.phase = 'playing';
    this.winner = null;
    this.drawn = null;
    this.dir = 1;
    this.drawPile = shuffle(buildDeck(), this.rnd);
    this.discard = [];
    for (const p of this.players) { p.hand = []; p.lastCardSaid = false; }
    for (let k = 0; k < HAND_SIZE; k++) for (const p of this.players) p.hand.push(this.drawPile.pop());
    // first card: always a number card
    let first;
    for (;;) {
      first = this.drawPile.pop();
      if (isNumber(first)) break;
      this.drawPile.unshift(first);
    }
    this.discard.push(first);
    this.color = first.color;
    // the player after the host starts, so the host (who pressed start) isn't first every time
    this.turn = (this.players.findIndex((p) => p.id === this.hostId) + this.round) % this.players.length;
    this.emit('start', { pid: this.current().id });
    return { ok: true };
  }

  backToLobby(pid) {
    if (pid !== this.hostId) return { ok: false, error: 'Only the host can do that.' };
    if (this.phase !== 'over') return { ok: false, error: 'Round not over.' };
    this.phase = 'lobby';
    for (const p of this.players) p.hand = [];
    this.discard = [];
    this.drawPile = [];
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
    if (p.hand.length > 1) p.lastCardSaid = false;
    return got;
  }

  play(pid, cardId, chosenColor) {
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

    const base = { pid, card, color: this.color };
    if (p.hand.length === 0) {
      this.phase = 'over';
      this.winner = pid;
      p.wins++;
      // a final +2/+4 still lands, for the fun of it
      if (card.value === 'draw2' || card.value === 'wild4') {
        const victim = this.players[this.nextIndex()];
        this.giveCards(victim, card.value === 'draw2' ? 2 : 4);
      }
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
    if (p.hand.length === 1 && !p.lastCardSaid) { p.lastCardSaid = true; extra.lastCard = true; }
    this.emit(ev, extra);
    return { ok: true };
  }

  draw(pid) {
    if (this.phase !== 'playing') return { ok: false, error: 'Not playing.' };
    const p = this.current();
    if (!p || p.id !== pid) return { ok: false, error: "It's not your turn." };
    if (this.drawn && this.drawn.pid === pid) return { ok: false, error: 'You already drew. Play it or keep it.' };
    const c = this.takeFromPile();
    if (!c) { // nothing left anywhere: just pass
      this.turn = this.nextIndex();
      this.emit('pass', { pid, next: this.current().id });
      return { ok: true };
    }
    p.hand.push(c);
    p.lastCardSaid = false;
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
    this.emit('pass', { pid, next: this.current().id });
    return { ok: true };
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
  publicState() {
    const cur = this.current();
    return {
      phase: this.phase,
      round: this.round,
      hostId: this.hostId,
      players: this.players.map((p) => ({
        id: p.id, name: p.name, count: p.hand.length, connected: p.connected, wins: p.wins,
      })),
      turn: this.phase === 'playing' && cur ? cur.id : null,
      dir: this.dir,
      top: this.top(),
      color: this.color,
      pile: this.drawPile.length,
      winner: this.winner,
      event: this.event,
    };
  }

  privateState(pid) {
    const p = this.player(pid);
    if (!p) return null;
    return {
      pid,
      hand: sortHand(p.hand),
      playable: this.playable(pid),
      drawnCardId: this.drawn && this.drawn.pid === pid ? this.drawn.cardId : null,
      isHost: this.hostId === pid,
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

module.exports = { Game, buildDeck, COLORS, MAX_PLAYERS };
