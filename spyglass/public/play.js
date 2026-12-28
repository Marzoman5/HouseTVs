/* Spyglass phone. Clue-givers get the key; everyone else sees only what's been turned over. */
(function () {
  'use strict';
  var T = SG.TEAM, ICON = SG.ICON, esc = SG.esc, SFX = window.SFX || { play: function () {}, unlock: function () {} };
  var $ = function (id) { return document.getElementById(id); };
  var LS_TOKEN = 'spy_token', LS_NAME = 'spy_name';
  var ws = null, retry = 800, state = null, me = null, pid = null, token = null, lastSeq = 0;
  var pick = -1, num = 1, wasMine = false;

  try { token = localStorage.getItem(LS_TOKEN); $('name').value = localStorage.getItem(LS_NAME) || ''; } catch (e) {}
  var lenses = document.querySelectorAll('.lens');
  for (var li = 0; li < lenses.length; li++) lenses[li].innerHTML = ICON.lens;
  document.addEventListener('touchstart', function () { SFX.unlock(); }, { passive: true });

  function show(id) {
    var s = document.querySelectorAll('.screen');
    for (var i = 0; i < s.length; i++) s[i].className = s[i].id === id ? 'screen on' : 'screen';
  }
  var toastT = null;
  function toast(msg, color, ms) {
    var t = $('toast'); t.textContent = msg; t.style.background = color || '#ff6b45'; t.className = 'on';
    clearTimeout(toastT); toastT = setTimeout(function () { t.className = ''; }, ms || 2400);
  }
  function buzz(p) { try { if (navigator.vibrate) navigator.vibrate(p); } catch (e) {} }
  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function player(id) { for (var i = 0; i < state.players.length; i++) if (state.players[i].id === id) return state.players[i]; return null; }
  function nm(id) { if (id === 'shadow') return 'The shadow'; var p = player(id); return p ? p.name : '?'; }

  function badge(el) {
    var tm = T[me.team];
    el.style.background = tm.color;
    el.innerHTML = '<span class="ic">' + ICON[me.team] + '</span>' + esc(nm(pid)) + ' &middot; ' + tm.name + ' &middot; ' + (me.clue ? 'CLUE-GIVER' : 'GUESSER');
  }

  // ---- join -------------------------------------------------------------------------
  $('joinForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var n = $('name').value.trim();
    if (!n) { toast('Type your name first'); return; }
    try { localStorage.setItem(LS_NAME, n); } catch (err) {}
    $('name').blur();
    SFX.play('tap');
    send({ t: 'join', name: n });
  });
  $('leaveBtn').onclick = function () { if (confirm('Leave the game?')) send({ t: 'leave' }); };

  // ---- teams (lobby, and the host menu) ----------------------------------------------------------
  function teamsHTML(editable) {
    var html = '';
    var teams = ['a', 'b'];
    for (var k = 0; k < 2; k++) {
      var t = teams[k], tm = T[t], ps = state.players.filter(function (p) { return p.team === t; });
      html += '<div class="team" style="border-color:' + (me.team === t ? tm.color : 'transparent') + '"><h4 style="color:' + tm.color + '"><span class="ic">' + ICON[t] + '</span>' + tm.name +
        ' <small style="opacity:.6">(' + ps.length + ')</small></h4>';
      if (!ps.length) html += '<div class="empty">' + (state.players.length >= 2 ? 'Empty: everyone plays together against the shadow' : 'Nobody yet') + '</div>';
      for (var i = 0; i < ps.length; i++) {
        var p = ps[i];
        html += '<div class="row"><span class="nm">' + esc(p.name) + '</span>' + (p.clue ? '<span class="tg clue">CLUES</span>' : '') +
          (p.id === state.hostId ? '<span class="tg">HOST</span>' : '') + (p.id === pid ? '<span class="tg">YOU</span>' : '') + (!p.connected ? '<span class="tg">AWAY</span>' : '');
        if (editable) {
          html += '<button class="sw" data-a="sw" data-p="' + p.id + '" style="background:' + T[t === 'a' ? 'b' : 'a'].color + '">&rarr; ' + T[t === 'a' ? 'b' : 'a'].name + '</button>';
          if (!p.clue) html += '<button data-a="cg" data-p="' + p.id + '" title="Make clue-giver">&#128269;</button>';
          html += '<button data-a="nm" data-p="' + p.id + '">&#9998;</button>';
          if (p.id !== pid) html += '<button data-a="rm" data-p="' + p.id + '">&#10005;</button>';
        } else if (p.id === pid) {
          html += '<button data-a="me" data-p="' + p.id + '">&#9998;</button>';
        }
        html += '</div>';
      }
      html += '</div>';
    }
    return html;
  }
  function onTeams(e) {
    var b = e.target;
    while (b && b.tagName !== 'BUTTON' && b !== this) b = b.parentNode;
    if (!b || b === this) return;
    var a = b.getAttribute('data-a'), t = b.getAttribute('data-p'), p = player(t);
    SFX.play('tap');
    if (a === 'sw') send({ t: 'team', target: t, team: p.team === 'a' ? 'b' : 'a' });
    else if (a === 'cg') send({ t: 'cluegiver', target: t });
    else if (a === 'nm' || a === 'me') {
      var n = prompt('Name:', p.name);
      if (n && n.trim()) { send({ t: 'rename', target: t, name: n.trim().slice(0, 14) }); if (t === pid) try { localStorage.setItem(LS_NAME, n.trim()); } catch (err) {} }
    } else if (a === 'rm' && confirm('Remove ' + p.name + '?')) send({ t: 'kick', target: t });
  }
  $('teamsBox').addEventListener('click', onTeams);
  $('teamsBox2').addEventListener('click', onTeams);
  $('pickA').onclick = function () { if (me.team !== 'a') { send({ t: 'team', target: pid, team: 'a' }); SFX.play('tap'); } };
  $('pickB').onclick = function () { if (me.team !== 'b') { send({ t: 'team', target: pid, team: 'b' }); SFX.play('tap'); } };
  $('clueMe').onclick = function () { if (!me.clue) { send({ t: 'cluegiver', target: pid }); SFX.play('tap'); } };
  $('shuffleBtn').onclick = function () { send({ t: 'shuffle' }); buzz(20); };
  $('startBtn').onclick = function () { send({ t: 'start' }); buzz(30); };

  function renderLobby() {
    badge($('meBadge'));
    var pa = $('pickA'), pb = $('pickB');
    pa.innerHTML = '<span class="ic">' + ICON.a + '</span>' + T.a.name; pb.innerHTML = '<span class="ic">' + ICON.b + '</span>' + T.b.name;
    pa.className = 'tb' + (me.team === 'a' ? ' on' : ''); pb.className = 'tb' + (me.team === 'b' ? ' on' : '');
    pa.style.background = me.team === 'a' ? T.a.color : 'rgba(255,255,255,0.07)';
    pb.style.background = me.team === 'b' ? T.b.color : 'rgba(255,255,255,0.07)';
    $('clueMe').className = 'big ghost' + (me.clue ? ' on' : '');
    $('clueMe').innerHTML = me.clue ? '&#128269; You give the clues this round &#10003;' : '&#128269; I&rsquo;ll give the clues this round';
    $('lobbySub').innerHTML = me.isHost ? 'Everyone picks their team and who gives the clues. You can also move people below, then START.'
      : 'Pick your team. One person per team gives the clues. ' + esc(nm(state.hostId)) + ' starts the round.';
    $('teamsBox').innerHTML = teamsHTML(me.isHost);
    $('hostLobby').style.display = me.isHost ? 'block' : 'none';
    $('startBtn').disabled = !!state.canStart;
    $('startWhy').textContent = state.canStart || '';
  }

  // ---- host menu ----------------------------------------------------------------------
  $('menuBtn').onclick = function () { SFX.play('tap'); renderMenu(); $('hostMenu').className = 'modal on'; };
  $('menuClose').onclick = function () { $('hostMenu').className = 'modal'; };
  $('hostMenu').addEventListener('click', function (e) { if (e.target === this) this.className = 'modal'; });
  $('newBtn').onclick = function () { if (state.phase !== 'playing' || confirm('Deal a new board now? This game ends.')) { send({ t: 'restart' }); $('hostMenu').className = 'modal'; } };
  $('lobbyBtn').onclick = function () { if (state.phase !== 'playing' || confirm('End this game and go to the teams screen?')) { send({ t: 'lobby' }); $('hostMenu').className = 'modal'; } };
  $('nextBtn').onclick = function () { send({ t: 'lobby' }); SFX.play('tap'); };
  $('musicBtn').onclick = function () { send({ t: 'music', on: !state.music }); };
  function renderMenu() {
    if (!state || !me) return;
    $('musicBtn').textContent = 'TV MUSIC: ' + (state.music ? 'ON' : 'OFF');
    $('teamsBox2').innerHTML = teamsHTML(true);
  }

  // ---- game ---------------------------------------------------------------------------
  (function () {
    var h = '';
    for (var n = 0; n <= 9; n++) h += '<button type="button" data-n="' + n + '">' + n + '</button>';
    $('nums').innerHTML = h;
  })();
  function paintNums() {
    var bs = $('nums').querySelectorAll('button');
    for (var i = 0; i < bs.length; i++) bs[i].className = Number(bs[i].getAttribute('data-n')) === num ? 'on' : '';
  }
  $('nums').addEventListener('click', function (e) { var n = e.target.getAttribute('data-n'); if (n != null) { num = Number(n); paintNums(); SFX.play('tap'); } });
  $('clueForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var w = $('clueWord').value.trim();
    if (!w) { toast('Type a one-word clue'); return; }
    if (/\s/.test(w)) { toast('One word only'); return; }
    send({ t: 'clue', word: w, n: num });
    $('clueWord').blur();
  });
  $('passBtn').onclick = function () { if (confirm('Stop guessing? The other team goes next.')) { send({ t: 'pass' }); pick = -1; } };

  $('grid').addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== this && el.className.indexOf('tile') < 0) el = el.parentNode;
    if (!el || el === this) return;
    var i = Number(el.getAttribute('data-i'));
    if (!canGuess()) {
      if (me.clue) toast('You give the clues; your team taps the words', '#5a6aa8');
      else if (state.turn !== me.team) toast('Not your team\u2019s turn', '#5a6aa8');
      else toast('Wait for your clue-giver', '#5a6aa8');
      return;
    }
    if (state.board[i].up) return;
    pick = pick === i ? -1 : i; // tap again to un-pick
    buzz(10); SFX.play('tap');
    renderGame();
  });
  $('revealBtn').onclick = function () {
    if (pick < 0 || !canGuess()) return;
    send({ t: 'guess', idx: pick }); pick = -1; buzz(30); SFX.play('card');
  };
  function canGuess() { return state.phase === 'playing' && state.turn === me.team && !me.clue && state.step === 'guess'; }

  function renderGame() {
    var s = state, mine = s.turn === me.team, tm = T[s.turn];
    badge($('meBadge2'));
    $('menuBtn').className = 'iconbtn' + (me.isHost ? ' on' : '');
    var main = '', sub = '';
    if (s.phase === 'over') {
      var won = s.winner === me.team;
      main = won ? 'Your team wins!' : (s.shadow === s.winner ? 'The shadow wins' : T[s.winner].name + ' wins');
      sub = s.why === 'trap' ? 'Someone found the trap!' : 'All words found';
      sub += me.isHost ? '' : ' &middot; waiting for ' + esc(nm(s.hostId)) + ' to start the next round';
    } else if (s.step === 'clue') {
      if (mine && me.clue) { main = 'Your clue!'; sub = 'Coloured edges show your team&rsquo;s words. Avoid the black one.'; }
      else { main = (mine ? 'Your' : tm.name + '&rsquo;s') + ' clue-giver is thinking'; sub = mine ? 'Get ready to guess' : 'Talk it over quietly&hellip;'; }
    } else {
      var left = s.left < 0 ? 'no limit' : s.left + ' left';
      main = '&ldquo;' + esc(s.clue.word) + '&rdquo; &middot; ' + s.clue.n;
      sub = mine ? (me.clue ? 'Your team is guessing (' + left + '). Keep a poker face!' : 'Pick a word, then press REVEAL (' + left + ')') : tm.name + ' is guessing (' + left + ')';
    }
    $('statusMain').innerHTML = main;
    $('statusSub').innerHTML = sub;
    $('status').className = (mine && s.phase === 'playing' && ((me.clue && s.step === 'clue') || (!me.clue && s.step === 'guess'))) ? 'mine' : '';

    var h = '', key = me.key, guess = canGuess();
    if (!guess) pick = -1;
    for (var i = 0; i < s.board.length; i++) {
      var c = s.board[i], kind = c.kind || (key ? key[i] : null);
      var cls = 'tile', style = '';
      if (s.phase === 'over') cls += ' k-' + c.kind + (c.up ? '' : ' shown');
      else if (c.up) cls += ' k-' + c.kind + ' up';
      else if (key && kind === 'x') cls += ' keyx';
      else if (key) style = ' style="box-shadow: inset 0 0 0 4px ' + (kind === 'n' ? '#b3a685' : T[kind].color) + '"';
      if (c.w.length > 9) cls += ' lw2'; else if (c.w.length > 7) cls += ' lw';
      if (guess && !c.up) cls += ' can';
      if (i === pick) cls += ' pick';
      h += '<button class="' + cls + '" data-i="' + i + '"' + style + '>' + esc(c.w) + '</button>';
    }
    $('grid').innerHTML = h;
    var giving = s.phase === 'playing' && mine && me.clue && s.step === 'clue';
    $('clueForm').style.display = giving ? 'block' : 'none';
    if (giving && !wasMine) { $('clueWord').value = ''; num = 1; paintNums(); buzz([60, 60, 60]); SFX.play('myturn'); }
    if (guess && !wasMine) { buzz([60, 60, 60]); SFX.play('myturn'); }
    wasMine = giving || guess;
    $('revealBtn').style.display = guess && pick >= 0 ? 'block' : 'none';
    if (pick >= 0) $('revealBtn').innerHTML = 'REVEAL &ldquo;' + esc(s.board[pick].w.toUpperCase()) + '&rdquo;';
    $('passBtn').style.display = guess && pick < 0 ? 'block' : 'none';
    $('nextBtn').style.display = s.phase === 'over' && me.isHost ? 'block' : 'none';
    $('actNote').innerHTML = '';
    if ($('hostMenu').className.indexOf('on') >= 0) renderMenu();
  }

  function phoneEvent(ev) {
    if (ev.type === 'reveal') {
      var team = ev.team === me.team;
      if (ev.result === 'right' && team) toast('Yes! That\u2019s one of ours', '#16a864', 1400);
      else if (ev.result === 'bystander' && team) toast('A bystander: turn over', '#8a7f66');
      else if (ev.result === 'enemy' && team) { toast('That was the other team\u2019s word!', T[ev.card].color); buzz(200); }
      else if (ev.result === 'trap') { toast(ev.team === me.team ? 'The trap! We lose\u2026' : 'They hit the trap!', '#d8233a', 3000); buzz([200, 100, 300]); }
    } else if (ev.type === 'start') { toast('New board! Watch the TV', '#16a864'); SFX.play('deal'); }
    else if (ev.type === 'clue' && ev.team === me.team && !me.clue) { toast('Clue: ' + ev.word + ' ' + ev.n, T[me.team].color, 2600); }
  }

  function render() {
    if (!me) return;
    var ev = state.event, fresh = ev && ev.seq > lastSeq && lastSeq > 0;
    if (fresh) phoneEvent(ev);
    if (state.phase === 'lobby') { show('lobby'); renderLobby(); wasMine = false; }
    else { show('game'); renderGame(); }
    if (ev) lastSeq = ev.seq;
  }

  // ---- connection ---------------------------------------------------------------------------
  function connect() {
    ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/spyglass/ws');
    ws.onopen = function () { retry = 800; $('conn').style.display = 'none'; if (token) send({ t: 'join', token: token }); else show('join'); };
    ws.onmessage = function (m) {
      var msg; try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.t === 'you') { pid = msg.pid; token = msg.token; try { localStorage.setItem(LS_TOKEN, token); } catch (e) {} }
      else if (msg.t === 'need-name') { pid = null; me = null; token = null; try { localStorage.removeItem(LS_TOKEN); } catch (e) {} show('join');
        $('joinMsg').innerHTML = 'Been here before? Type the same name to get your seat back.'; }
      else if (msg.t === 'state') { state = msg.state; me = msg.me; if (me) render(); }
      else if (msg.t === 'error') { toast(msg.error); if (msg.fatal) { $('joinMsg').textContent = msg.error; show('join'); } }
      else if (msg.t === 'left') { pid = null; me = null; token = null; try { localStorage.removeItem(LS_TOKEN); } catch (e) {} $('hostMenu').className = 'modal'; show('join'); $('joinMsg').textContent = 'You left the game.'; }
    };
    ws.onclose = function () { $('conn').style.display = 'block'; setTimeout(connect, retry); retry = Math.min(retry * 1.6, 5000); };
  }
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { send({ t: 'hidden', hidden: true }); return; }
    retry = 800;
    if (ws) { ws.onclose = null; try { ws.close(); } catch (e) {} }
    connect();
  });
  show('join');
  connect();
})();
