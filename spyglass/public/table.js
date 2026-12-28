/* Spyglass TV table. ES5 only: the TV runs Tizen 3 WebKit (about Chromium 47). */
(function () {
  'use strict';
  var T = SG.TEAM, ICON = SG.ICON, esc = SG.esc;
  var W = 1920, H = 1080, CW = 208, CH = 152, GAP = 20;
  var $ = function (id) { return document.getElementById(id); };
  var stage = $('stage');
  var state = null, lastSeq = 0, cells = [], boardKey = '', qrLoaded = false;

  function fit() {
    var s = Math.min(window.innerWidth / W, window.innerHeight / H) || 1;
    stage.style.webkitTransform = 'scale(' + s + ')';
    stage.style.transform = 'scale(' + s + ')';
    stage.style.left = Math.max(0, (window.innerWidth - W * s) / 2) + 'px';
    stage.style.top = Math.max(0, (window.innerHeight - H * s) / 2) + 'px';
  }
  window.addEventListener('resize', fit);
  fit();
  $('logo').querySelector('.lens').innerHTML = ICON.lens;

  function sfx(n) { try { window.SFX.play(n); } catch (e) {} }
  function nameOf(id) { if (id === 'shadow') return 'The shadow'; for (var i = 0; i < state.players.length; i++) if (state.players[i].id === id) return state.players[i].name; return '?'; }

  // ---- board ------------------------------------------------------------------
  function sizeClass(w) { return w.length > 9 ? ' s' : w.length > 7 ? ' m' : ''; }
  function buildBoard() {
    var b = $('board'), html = '';
    for (var i = 0; i < state.board.length; i++) {
      var x = (i % 5) * (CW + GAP), y = Math.floor(i / 5) * (CH + GAP);
      html += '<div class="cell" style="left:' + x + 'px;top:' + y + 'px"><div class="card"><div class="stripe"></div><div class="ic"></div>' +
        '<div class="w' + sizeClass(state.board[i].w) + '">' + esc(state.board[i].w) + '</div></div></div>';
    }
    b.innerHTML = html;
    cells = b.querySelectorAll('.cell');
  }
  function renderBoard() {
    var key = '';
    for (var i = 0; i < state.board.length; i++) key += state.board[i].w + ',';
    if (key !== boardKey) { boardKey = key; buildBoard(); }
    for (var k = 0; k < state.board.length; k++) {
      var c = state.board[k], el = cells[k];
      var cls = 'cell' + (c.kind ? ' k-' + c.kind : '') + (c.up ? ' up' : (c.kind ? ' shown' : ''));
      if (el.className.indexOf(' flip') >= 0) cls += ' flip';
      if (el.className !== cls) {
        el.className = cls;
        el.querySelector('.ic').innerHTML = c.kind ? ICON[c.kind] : '';
      }
    }
  }
  function flipCell(i) {
    var el = cells[i];
    if (!el) return;
    el.className = el.className.replace(' flip', '');
    void el.offsetWidth;
    el.className += ' flip';
    setTimeout(function () { el.className = el.className.replace(' flip', ''); }, 600);
  }

  // ---- panels ---------------------------------------------------------------------
  function renderPanel(t) {
    var p = $(t === 'a' ? 'panelA' : 'panelB'), tm = T[t], html = '';
    var shadow = state.shadow === t;
    html += '<div class="emb" style="color:' + tm.color + '">' + ICON[t] + '</div>';
    html += '<div class="tname" style="color:' + tm.color + '">' + (shadow ? 'SHADOW ' : '') + tm.name + '</div>';
    if (state.phase !== 'lobby') {
      html += '<div class="left"><div class="n">' + state.remaining[t] + '</div><div class="l">WORDS TO FIND</div></div>';
      html += '<div class="turnTag" style="background:' + tm.color + '">THEIR TURN</div>';
    }
    if (shadow) {
      html += '<div class="shadowNote">' + (state.phase === 'lobby' ? 'Everyone is on ' + T[t === 'a' ? 'b' : 'a'].name + '.<br>You play together against the shadow.'
        : 'Turns over one of its words<br>after each of your turns.') + '</div>';
    } else {
      html += '<div class="cap">AGENTS</div>';
      var ps = state.players.filter(function (q) { return q.team === t; });
      ps.sort(function (x, y) { return (y.clue ? 1 : 0) - (x.clue ? 1 : 0); });
      for (var i = 0; i < ps.length; i++) {
        html += '<div class="p' + (ps[i].clue ? ' clue' : '') + (!ps[i].connected ? ' away' : '') + '">' +
          (ps[i].clue ? '<span class="tg" style="background:' + tm.light + '">CLUES</span>' : '') + esc(ps[i].name) + '</div>';
      }
      if (!ps.length) html += '<div class="p away">nobody yet</div>';
      if (state.phase !== 'lobby') {
        var cl = state.log.filter(function (e) { return e.kind === 'clue' && e.team === t; }).slice(0, 4);
        if (cl.length) {
          html += '<div class="cap">CLUES</div><div class="clues">';
          for (var j = 0; j < cl.length; j++) html += '<div>' + esc(cl[j].word) + '<span>' + cl[j].n + '</span></div>';
          html += '</div>';
        }
      }
    }
    p.innerHTML = html;
    var myTurn = state.phase === 'playing' && state.turn === t;
    p.className = 'panel' + (myTurn ? ' on turn' : (state.phase !== 'playing' ? ' on' : ''));
    p.style.borderColor = state.phase === 'playing' && state.turn === t ? tm.color : 'rgba(244,236,220,0.08)';
  }

  // ---- clue bar ------------------------------------------------------------------------
  function renderClue() {
    var b = $('clueBar'), s = state;
    if (s.phase === 'lobby') {
      b.innerHTML = '<div class="wait">Pick your teams, then the host taps <b style="color:#ffd36b">START</b></div>';
    } else if (s.phase === 'over') {
      b.innerHTML = '';
    } else {
      var tm = T[s.turn];
      var giver = null;
      for (var i = 0; i < s.players.length; i++) if (s.players[i].team === s.turn && s.players[i].clue) giver = s.players[i];
      if (s.step === 'clue') {
        b.innerHTML = '<div class="wait"><span style="color:' + tm.color + '">' + esc(giver ? giver.name : tm.name) + '</span> is thinking of a clue&hellip;</div>';
      } else {
        var left = s.left < 0 ? 'NO LIMIT' : s.left + (s.left === 1 ? ' GUESS LEFT' : ' GUESSES LEFT');
        b.innerHTML = '<div class="who" style="color:' + tm.color + '">' + tm.name + '&rsquo;S CLUE</div>' +
          '<span class="word">' + esc(s.clue.word) + '</span><span class="num" style="background:' + tm.color + '">' + s.clue.n + '</span>' +
          '<span class="left">' + left + '</span>';
      }
    }
  }

  // ---- flash + winner ---------------------------------------------------------------------
  var flashT = null;
  function flash(big, small, color) {
    var f = $('flash');
    $('flashBig').innerHTML = big;
    $('flashBig').style.background = color;
    $('flashSmall').innerHTML = small || '';
    f.className = '';
    void f.offsetWidth;
    f.className = 'show';
    clearTimeout(flashT);
    flashT = setTimeout(function () { f.className = ''; }, 1900);
  }
  function renderWinner() {
    var box = $('winner'), s = state;
    if (s.phase !== 'over' || !s.winner) { box.style.display = 'none'; return; }
    var tm = T[s.winner];
    box.style.display = 'block';
    box.style.borderColor = tm.color;
    $('winEmblem').innerHTML = ICON[s.winner];
    $('winEmblem').style.color = tm.color;
    $('winTitle').innerHTML = (s.shadow === s.winner ? 'THE SHADOW' : tm.name) + ' WINS';
    $('winTitle').style.color = tm.color;
    var loser = T[s.winner === 'a' ? 'b' : 'a'].name;
    $('winSub').innerHTML = s.why === 'trap' ? loser + ' found the trap!' : (s.shadow === s.winner ? 'It found all its words first' : 'Every word found');
    $('winHint').innerHTML = 'Next round: pick teams and clue-givers on your phones';
  }

  function onEvent(ev) {
    if (ev.type === 'clue') { sfx('turn'); }
    else if (ev.type === 'reveal') {
      flipCell(ev.idx);
      var tm = T[ev.team], who = esc(nameOf(ev.pid));
      if (ev.result === 'right') sfx('card');
      else if (ev.result === 'bystander') { sfx('oops'); flash('BYSTANDER', who + '&rsquo;s pick ends ' + tm.name + '&rsquo;s turn', '#8a7f66'); }
      else if (ev.result === 'enemy') { var ot = T[ev.card]; sfx('catch'); flash(ot.name + '!', who + ' found the other team&rsquo;s word', ot.color); }
      else if (ev.result === 'trap') { sfx('big'); flash('THE TRAP', who + ' turned over the trap!', '#d8233a'); }
      if (ev.shadowIdx != null) setTimeout(function () { flipCell(ev.shadowIdx); sfx('draw'); }, 1200);
      if (ev.winner) setTimeout(function () { sfx('win'); }, 900);
    } else if (ev.type === 'pass') {
      sfx('skip');
      if (ev.shadowIdx != null) setTimeout(function () { flipCell(ev.shadowIdx); sfx('draw'); }, 700);
    } else if (ev.type === 'start') { sfx('deal'); }
    else if (ev.type === 'join') { sfx('join'); }
  }

  function render() {
    var s = state, lobby = s.phase === 'lobby';
    $('lobby').style.display = lobby ? 'block' : 'none';
    $('board').style.display = lobby ? 'none' : 'block';
    if (lobby) {
      if (!qrLoaded) { $('qr').src = '/spyglass/qr.svg?_=' + Date.now(); qrLoaded = true; }
      $('url').textContent = s.joinUrl.replace(/^http:\/\//, '');
      $('lobbyHint').innerHTML = s.players.length ? (s.canStart ? esc(s.canStart) : 'Teams look good! Host: tap START on your phone.') : 'Everyone scans with their phone camera';
    } else renderBoard();
    $('roundTag').textContent = s.round ? 'GAME ' + s.round : '';
    renderPanel('a'); renderPanel('b');
    renderClue();
    renderWinner();
    try { window.SFX.music(!!s.music && !document.hidden && s.phase !== 'lobby', 'jazz'); } catch (e) {}
    var ev = s.event;
    if (ev && ev.seq > lastSeq && lastSeq > 0) onEvent(ev);
    if (ev) lastSeq = ev.seq;
  }
  document.addEventListener('visibilitychange', function () { if (document.hidden) { try { window.SFX.music(false); } catch (e) {} } });

  // ---- connection ----------------------------------------------------------------------
  var ws = null;
  function connect() {
    ws = new WebSocket('ws://' + location.host + '/spyglass/ws');
    ws.onopen = function () { $('offline').style.display = 'none'; ws.send(JSON.stringify({ t: 'tv' })); };
    ws.onmessage = function (m) {
      var msg; try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.t === 'state') { state = msg.state; window.__lastState = state; render(); }
    };
    ws.onclose = function () { $('offline').style.display = 'block'; setTimeout(connect, 1500); };
  }
  connect();
})();
