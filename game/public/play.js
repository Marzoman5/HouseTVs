/* Famo! phone controller. Your hand lives only here; the TV sees just the count. */
(function () {
  'use strict';
  var CC = window.CC, esc = CC.esc, SFX = window.SFX;
  var $ = function (id) { return document.getElementById(id); };
  var LS_TOKEN = 'famo_token', LS_NAME = 'famo_name';
  var ws = null, retry = 800, state = null, me = null, pid = null, token = null, lastSeq = 0, wasMyTurn = false;
  var pendingWild = null, handIds = {}, firstHand = true, coolUntil = 0;

  try { token = localStorage.getItem(LS_TOKEN); $('name').value = localStorage.getItem(LS_NAME) || ''; } catch (e) {}

  $('joinCards').innerHTML = CC.cardHTML({ color: 'red', value: '7' }) + CC.cardHTML({ color: 'yellow', value: 'reverse' }) +
    CC.cardHTML({ color: 'green', value: 'draw2' }) + CC.cardHTML({ color: 'wild', value: 'wild4' });

  // floating sparks
  (function () {
    var h = '';
    for (var i = 0; i < 18; i++) {
      h += '<i style="left:' + Math.round(Math.random() * 100) + '%;animation-duration:' + (7 + Math.random() * 9).toFixed(1) +
        's;animation-delay:' + (-Math.random() * 12).toFixed(1) + 's"></i>';
    }
    $('sparks').innerHTML = h;
  })();

  // any tap unlocks sound on phones
  document.addEventListener('touchstart', function () { SFX.unlock(); }, { passive: true });
  document.addEventListener('mousedown', function () { SFX.unlock(); });

  function show(id) {
    var s = document.querySelectorAll('.screen');
    for (var i = 0; i < s.length; i++) {
      var want = s[i].id === id;
      if (want && s[i].className.indexOf(' on') < 0) s[i].className = 'screen on';
      else if (!want) s[i].className = 'screen';
    }
  }
  var toastT = null;
  function toast(msg, color, ms) {
    var t = $('toast');
    t.textContent = msg;
    t.style.background = color || '#ff3d6e';
    t.className = 'on';
    clearTimeout(toastT);
    toastT = setTimeout(function () { t.className = ''; }, ms || 2600);
  }
  function buzz(p) { try { if (navigator.vibrate) navigator.vibrate(p); } catch (e) {} }
  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function idx(id) { for (var i = 0; i < state.players.length; i++) if (state.players[i].id === id) return i; return -1; }
  function nm(id) { var i = idx(id); return i < 0 ? '' : state.players[i].name; }
  function nmYou(id) { return id === pid ? 'You' : nm(id); }

  // ---- join ---------------------------------------------------------------------
  $('joinForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var n = $('name').value.trim();
    if (!n) { $('name').focus(); toast('Type your name first'); return; }
    try { localStorage.setItem(LS_NAME, n); } catch (err) {}
    $('name').blur();
    SFX.play('tap');
    send({ t: 'join', name: n });
  });

  // ---- lobby + host order editor --------------------------------------------------------
  $('startBtn').onclick = function () { send({ t: 'start' }); buzz(30); };
  $('leaveBtn').onclick = function () { if (confirm('Leave the table?')) send({ t: 'leave' }); };
  $('againBtn').onclick = function () { send({ t: 'lobby' }); buzz(30); SFX.play('tap'); };

  function playerRows(editable) {
    var html = '', n = state.players.length;
    for (var i = 0; i < n; i++) {
      var p = state.players[i];
      html += '<li><span class="dot" style="background:' + CC.SEAT[i % 10] + '">' + (i + 1) + '</span><span class="nm">' + esc(p.name) +
        (p.id === state.hostId ? '<span class="tg">host</span>' : '') + (p.id === pid ? '<span class="tg">you</span>' : '') +
        (!p.connected ? '<span class="tg">away</span>' : '') + '</span>';
      if (editable) {
        html += '<span class="ctl"><button data-a="nm" data-p="' + p.id + '">&#9998;</button><button data-a="up" data-p="' + p.id + '"' + (i === 0 ? ' disabled' : '') + '>&#9650;</button>' +
          '<button data-a="down" data-p="' + p.id + '"' + (i === n - 1 ? ' disabled' : '') + '>&#9660;</button>' +
          (p.id !== pid ? '<button class="rm" data-a="rm" data-p="' + p.id + '">&#10005;</button>' : '') + '</span>';
      }
      html += '</li>';
    }
    return html;
  }
  function onListClick(e) {
    var b = e.target;
    while (b && b.tagName !== 'BUTTON' && b !== this) b = b.parentNode;
    if (!b || b === this) return;
    var a = b.getAttribute('data-a'), t = b.getAttribute('data-p');
    SFX.play('tap');
    if (a === 'up') send({ t: 'move', target: t, delta: -1 });
    else if (a === 'down') send({ t: 'move', target: t, delta: 1 });
    else if (a === 'nm') {
      var n = prompt('New name for ' + nm(t) + ':', nm(t));
      if (n && n.trim()) send({ t: 'rename', target: t, name: n.trim().slice(0, 14) });
    }
    else if (a === 'rm' && confirm('Remove ' + nm(t) + ' from the table? Their cards go back in the pile.')) send({ t: 'kick', target: t });
  }
  $('lobbyList').addEventListener('click', onListClick);
  $('orderList').addEventListener('click', onListClick);

  function renderLobby() {
    $('lobbyList').innerHTML = playerRows(me.isHost);
    $('youAre').innerHTML = 'Hi ' + esc(nm(pid)) + '! <span style="font-size:16px;opacity:.6">&#9998;</span>';
    $('lobbySub').innerHTML = me.isHost ? 'You&rsquo;re the host. Use &#9650;&#9660; to set the seat order.' : 'Look at the TV &mdash; you&rsquo;re at the table!';
    var n = state.players.length;
    $('startBtn').style.display = me.isHost ? 'block' : 'none';
    $('lobbyMenuBtn').style.display = me.isHost ? 'block' : 'none';
    if ($('hostMenu').className.indexOf('on') >= 0) renderMenu();
    $('startBtn').disabled = n < 2;
    $('startBtn').textContent = n < 2 ? 'WAITING FOR PLAYERS' : 'START GAME (' + n + ' players)';
    $('lobbyWait').innerHTML = me.isHost ? (n < 2 ? 'Get someone else to scan the QR code on the TV' : 'Seat 1 goes first. Everyone in? Tap start!')
      : 'Waiting for ' + esc(nm(state.hostId)) + ' to start&hellip;';
  }

  // host menu
  $('menuBtn').onclick = function () { SFX.play('tap'); renderMenu(); $('hostMenu').className = 'modal on'; };
  $('menuClose').onclick = function () { $('hostMenu').className = 'modal'; };
  $('hostMenu').addEventListener('click', function (e) { if (e.target === this) this.className = 'modal'; });
  $('qrBtn').onclick = function () { SFX.play('tap'); send({ t: 'qr', open: !state.joinOpen }); };
  $('restartBtn').onclick = function () {
    if (confirm('Start a new round now? Everyone gets 7 new cards.')) { send({ t: 'restart' }); $('hostMenu').className = 'modal'; }
  };
  $('lobbyBtn').onclick = function () {
    if (state.phase !== 'playing' || confirm('End this round and go back to the QR code? Cards are thrown away; everyone stays seated.')) {
      send({ t: 'lobby' }); $('hostMenu').className = 'modal';
    }
  };
  $('musicBtn').onclick = function () { SFX.play('tap'); send({ t: 'music', on: !state.music }); };
  var TRACKS = [['random', '&#127922; Random'], ['party', 'Party'], ['chill', 'Chill'], ['disco', 'Disco'], ['arcade', 'Arcade'], ['jazz', 'Jazz']];
  var THEMES = [['random', '&#127922; Random'], ['classic', 'Classic'], ['royal', 'Royal'], ['casino', 'Casino'], ['midnight', 'Midnight'], ['beach', 'Beach']];
  function chips(list, pick, now, kind) {
    var h = '';
    for (var i = 0; i < list.length; i++) {
      var v = list[i][0];
      h += '<button class="chip' + (v === pick ? ' on' : '') + '" data-k="' + kind + '" data-v="' + v + '">' + list[i][1] +
        (v === 'random' && pick === 'random' && now ? ' <small>(' + now + ')</small>' : '') + '</button>';
    }
    return h;
  }
  function onChip(e) {
    var b = e.target;
    while (b && b.tagName !== 'BUTTON' && b !== this) b = b.parentNode;
    if (!b || b === this) return;
    SFX.play('tap');
    send({ t: 'style', kind: b.getAttribute('data-k'), value: b.getAttribute('data-v') });
  }
  $('trackChips').addEventListener('click', onChip);
  $('themeChips').addEventListener('click', onChip);
  $('lobbyMenuBtn').onclick = $('menuBtn').onclick;
  function renderMenu() {
    if (!state || !me) return;
    $('trackChips').innerHTML = chips(TRACKS, state.trackPick, state.track, 'track');
    $('themeChips').innerHTML = chips(THEMES, state.themePick, state.theme, 'theme');
    var playing = state.phase === 'playing';
    $('qrBtn').style.display = $('restartBtn').style.display = $('lobbyBtn').style.display = playing ? 'block' : 'none';
    $('qrBtn').textContent = state.joinOpen ? 'HIDE THE QR CODE' : 'ADD A PLAYER (show QR on TV)';
    $('qrBtn').className = 'big ' + (state.joinOpen ? 'grey' : 'yellow');
    $('musicBtn').textContent = 'TV MUSIC: ' + (state.music ? 'ON' : 'OFF');
    $('orderList').innerHTML = playerRows(true);
  }

  // ---- game ---------------------------------------------------------------------
  function cardSize(n) {
    var w = Math.min(window.innerWidth, 560) - 20;
    var perRow = n <= 8 ? 4 : n <= 15 ? 5 : 6;
    return Math.max(10, Math.min(24, (w / perRow - 8) / 5));
  }
  function colorWord(c) { return '<b style="color:' + CC.HEX[c] + '">' + CC.NAMES[c] + '</b>'; }

  function moveHTML(m) {
    var ic = '', who = esc(nmYou(m.pid) || '?');
    if (m.kind === 'play') {
      ic = CC.cardHTML(m.card);
      if (m.card.color === 'wild') who += ' &rarr; ' + CC.NAMES[m.color].charAt(0) + CC.NAMES[m.color].slice(1).toLowerCase();
    } else if (m.kind === 'draw') { ic = CC.backHTML(); who += ' drew'; }
    else if (m.kind === 'pass') { ic = '<span class="badge" style="background:#5a4fa8">PASS</span>'; }
    else if (m.kind === 'famo') { ic = '<span class="badge" style="background:#ff3d6e">FAMO!</span>'; }
    else if (m.kind === 'catch') { ic = '<span class="badge" style="background:#ff9f1a">CAUGHT</span>'; who += ' &rarr; ' + esc(nmYou(m.target)); }
    else if (m.kind === 'false') { ic = '<span class="badge" style="background:#7a6bd0">OOPS +' + m.drew + '</span>'; }
    else if (m.kind === 'joined') { ic = '<span class="badge" style="background:#16b864">JOINED</span>'; }
    return '<div class="mv"><div class="ic">' + ic + '</div><div class="who">' + who + '</div></div>';
  }

  function famoState() {
    var b = $('famoBtn'), left = coolUntil - Date.now();
    var myTurn = state.turn === pid;
    var hot = (me.hand.length === 1 && !me.called) || (myTurn && me.hand.length === 2 && me.playable.length && !me.preCalled && !me.drawnCardId);
    // someone else is on one card and hasn't called it: the button goes green
    var catchable = null;
    for (var i = 0; i < state.players.length; i++) {
      var q = state.players[i];
      if (q.id !== pid && q.count === 1 && !q.called) catchable = q;
    }
    var cls = '', label = 'FAMO!';
    if (left > 0) { cls = 'cool'; b.querySelector('.cd').textContent = Math.ceil(left / 1000) + 's'; }
    else if (hot) { cls = 'hot'; label = 'FAMO!'; b.querySelector('.cd').textContent = me.hand.length === 1 ? 'call it!' : 'call early'; }
    else if (catchable) { cls = 'catch'; label = 'CATCH!'; b.querySelector('.cd').textContent = esc(catchable.name).slice(0, 9); }
    else { b.querySelector('.cd').textContent = me.preCalled ? 'ready' : (me.hand.length === 1 && me.called ? 'called' : ''); }
    b.querySelector('.t').textContent = label;
    if (catchable && !famoState.alerted) { famoState.alerted = true; buzz([40, 40, 40]); }
    if (!catchable) famoState.alerted = false;
    if (b.className.indexOf('burst') >= 0) cls += ' burst';
    b.className = cls;
  }
  setInterval(function () { if (state && me && state.phase === 'playing') famoState(); }, 250);

  function renderGame() {
    var myTurn = state.turn === pid;
    var top = state.top;
    var topHtml = (top ? CC.cardHTML(top) : '') + '<div class="ring" style="border-color:' + (CC.HEX[state.color] || 'transparent') + ';color:' + (CC.HEX[state.color] || 'transparent') + '"></div>';
    if ($('topCard').getAttribute('data-top') !== (top && top.id)) { $('topCard').innerHTML = topHtml; $('topCard').setAttribute('data-top', top && top.id); }
    else $('topCard').querySelector('.ring').style.borderColor = CC.HEX[state.color];

    $('status').className = myTurn ? 'mine' : '';
    if (myTurn) {
      $('statusMain').textContent = me.drawnCardId ? 'Play it or keep it' : 'Your turn!';
      $('statusSub').innerHTML = me.drawnCardId ? 'You drew a card you can play' :
        (me.playable.length ? 'Tap a glowing card' : 'No match &mdash; draw') + ' &middot; ' + colorWord(state.color);
    } else {
      $('statusMain').innerHTML = esc(nm(state.turn)) + '&rsquo;s turn';
      $('statusSub').innerHTML = 'Colour ' + colorWord(state.color) + ' &middot; you have ' + me.hand.length;
    }
    $('bg').className = myTurn ? 'turn' : '';
    $('menuBtn').className = 'iconbtn' + (me.isHost ? ' on' : '');

    var mh = '';
    for (var m = 0; m < state.moves.length; m++) mh += moveHTML(state.moves[m]);
    $('moves').innerHTML = mh || '<div class="empty">No moves yet &mdash; ' + esc(nm(state.turn)) + ' goes first</div>';

    var html = '', n = state.players.length, start = Math.max(0, idx(pid));
    for (var k = 0; k < n; k++) {
      var i = (start + k) % n, p = state.players[i];
      html += '<div class="o' + (p.id === state.turn ? ' now' : '') + (p.id === pid ? ' me' : '') + '"><span class="dot" style="background:' + CC.SEAT[i % 10] + '">' +
        esc(p.name.charAt(0).toUpperCase()) + '</span>' + (p.id === pid ? 'You<span class="pen">&#9998;</span>' : esc(p.name)) +
        '<span class="n' + (p.count === 1 ? ' one' : '') + '">' + p.count + '</span></div>';
    }
    $('others').innerHTML = html;

    var ok = {}, i2;
    for (i2 = 0; i2 < me.playable.length; i2++) ok[me.playable[i2]] = true;
    var fs = cardSize(me.hand.length), h = '', newIds = {}, gotNew = false;
    for (i2 = 0; i2 < me.hand.length; i2++) {
      var c = me.hand[i2];
      newIds[c.id] = true;
      var isNew = !firstHand && !handIds[c.id];
      if (isNew) gotNew = true;
      h += '<div class="slot ' + (ok[c.id] ? 'ok' : 'no') + (c.id === me.drawnCardId ? ' drawn' : '') + (isNew ? ' newcard' : '') +
        '" data-id="' + c.id + '">' + CC.cardHTML(c) + '</div>';
    }
    handIds = newIds;
    firstHand = false;
    var hand = $('hand');
    hand.innerHTML = h;
    hand.className = myTurn ? 'myturn' : '';
    var cards = hand.querySelectorAll('.card');
    for (i2 = 0; i2 < cards.length; i2++) cards[i2].style.fontSize = fs + 'px';
    if (gotNew) SFX.play('draw');

    $('drawBtn').style.display = myTurn && !me.drawnCardId ? 'block' : 'none';
    $('keepBtn').style.display = myTurn && me.drawnCardId ? 'block' : 'none';
    $('waitNote').style.display = myTurn ? 'none' : 'block';
    $('waitNote').innerHTML = 'Watch for someone on <b>1 card</b> &mdash; hit FAMO! first!';
    if (myTurn && !wasMyTurn) { buzz([60, 60, 60]); SFX.play('myturn'); }
    wasMyTurn = myTurn;
    famoState();
    if ($('hostMenu').className.indexOf('on') >= 0) renderMenu();
  }

  function askRename() {
    var n = prompt('Change your name:', nm(pid));
    if (n && n.trim()) {
      n = n.trim().slice(0, 14);
      try { localStorage.setItem(LS_NAME, n); } catch (e) {}
      send({ t: 'rename', name: n });
      toast('You are now ' + n, '#16b864', 1500);
    }
  }
  $('others').addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== this && !(el.className && String(el.className).indexOf(' me') >= 0)) el = el.parentNode;
    if (el && el !== this) askRename();
  });
  $('youAre').addEventListener('click', askRename);
  $('hand').addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== this && !(el.className && String(el.className).indexOf('slot') === 0)) el = el.parentNode;
    if (!el || el === this) return;
    var id = el.getAttribute('data-id');
    if (state.turn !== pid) { toast('Wait for your turn', '#5a4fa8'); SFX.play('error'); return; }
    if (me.playable.indexOf(id) < 0) { toast(me.drawnCardId ? 'You can only play the card you drew' : "That card doesn't match"); buzz(120); SFX.play('error'); return; }
    var card = null;
    for (var i = 0; i < me.hand.length; i++) if (me.hand[i].id === id) card = me.hand[i];
    if (card && card.color === 'wild') { pendingWild = { id: id, el: el }; $('picker').className = 'modal on'; SFX.play('tap'); return; }
    playCard(id, null, el);
  });
  function playCard(id, color, el) {
    if (el) el.className += ' fly';
    buzz(25);
    SFX.play('card');
    send({ t: 'play', cardId: id, color: color });
  }
  var sws = document.querySelectorAll('.sw');
  for (var s = 0; s < sws.length; s++) {
    sws[s].onclick = function () {
      $('picker').className = 'modal';
      if (pendingWild) playCard(pendingWild.id, this.getAttribute('data-c'), pendingWild.el);
      pendingWild = null;
    };
  }
  $('pickCancel').onclick = function () { $('picker').className = 'modal'; pendingWild = null; };
  $('drawBtn').onclick = function () { send({ t: 'draw' }); buzz(25); };
  $('keepBtn').onclick = function () { send({ t: 'keep' }); SFX.play('tap'); };

  $('famoBtn').onclick = function () {
    if (Date.now() < coolUntil) { toast('Easy! One FAMO every 3 seconds.', '#5a4fa8', 1500); SFX.play('error'); return; }
    coolUntil = Date.now() + 3000;
    var b = this;
    b.className = b.className.replace(' burst', '') + ' burst';
    setTimeout(function () { b.className = b.className.replace(' burst', ''); }, 520);
    buzz(40);
    send({ t: 'famo' });
    famoState();
  };

  function onFamoResult(m) {
    var colors = { called: '#16b864', ready: '#16b864', caught: '#ff9f1a', grace: '#5a4fa8', false: '#ff3d6e', cooldown: '#5a4fa8', already: '#5a4fa8', idle: '#5a4fa8' };
    toast(m.msg, colors[m.result] || '#ff3d6e', 2400);
    if (m.result === 'called' || m.result === 'ready') SFX.play('famo');
    else if (m.result === 'caught') SFX.play('catch');
    else if (m.result === 'false') { SFX.play('oops'); buzz([200, 80, 200]); }
    else SFX.play('error');
  }

  // ---- over ---------------------------------------------------------------------
  function renderOver(fresh) {
    var won = state.winner === pid;
    $('overEmoji').innerHTML = won ? '&#127942;' : '&#127881;';
    $('overTitle').innerHTML = won ? 'You won!' : esc(nm(state.winner)) + ' won!';
    var mine = 0, i = idx(pid);
    if (i >= 0) mine = state.players[i].wins;
    $('overSub').innerHTML = 'You have ' + mine + (mine === 1 ? ' win' : ' wins') + ' tonight';
    $('againBtn').style.display = me.isHost ? 'block' : 'none';
    $('overWait').innerHTML = me.isHost ? 'Back to the lobby to change seats or add people' : 'Waiting for ' + esc(nm(state.hostId)) + ' to start the next round&hellip;';
    if (fresh) { SFX.play('win'); if (won) buzz([100, 50, 100, 50, 300]); }
  }

  // ---- what others did to me ------------------------------------------------------------
  function phoneEvent(ev) {
    if (ev.type === 'draw2' || ev.type === 'wild4') {
      if (ev.target === pid) { toast(nm(ev.pid) + ' hit you with +' + (ev.type === 'draw2' ? 2 : 4) + '!'); buzz([200, 80, 200]); SFX.play('big'); }
    } else if (ev.type === 'skip' && ev.target === pid) { toast(nm(ev.pid) + ' skipped you!'); buzz(200); SFX.play('skip'); }
    else if (ev.type === 'famo-catch' && ev.target === pid) { toast(nm(ev.pid) + ' caught you! Draw ' + ev.drew + '.'); buzz([300, 100, 300]); SFX.play('catch'); }
    else if (ev.type === 'famo-call' && ev.pid !== pid) { toast(nm(ev.pid) + ' called FAMO!', '#ff3d6e', 1800); }
    else if (ev.type === 'start') { firstHand = true; toast("Let's go! Look at the TV", '#16b864'); SFX.play('deal'); }
    else if (ev.type === 'qr-open' && me.isHost) { toast('The QR code is on the TV now', '#16b864'); }
  }

  function render() {
    if (!me) return;
    var ev = state.event, fresh = ev && ev.seq > lastSeq && lastSeq > 0;
    if (fresh) phoneEvent(ev);
    if (state.phase === 'lobby') { show('lobby'); renderLobby(); firstHand = true; }
    else if (state.phase === 'playing') { show('game'); renderGame(); }
    else { show('over'); renderOver(fresh && ev.type === 'win'); }
    if (ev) lastSeq = ev.seq;
  }

  // ---- connection -------------------------------------------------------------------------
  function connect() {
    ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/game/ws');
    ws.onopen = function () {
      retry = 800;
      $('conn').style.display = 'none';
      if (token) send({ t: 'join', token: token });
      else show('join');
    };
    ws.onmessage = function (m) {
      var msg;
      try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.t === 'you') {
        pid = msg.pid; token = msg.token;
        try { localStorage.setItem(LS_TOKEN, token); } catch (e) {}
      } else if (msg.t === 'need-name') {
        pid = null; me = null; token = null;
        try { localStorage.removeItem(LS_TOKEN); } catch (e) {}
        show('join');
        $('joinMsg').innerHTML = msg.state && msg.state.phase !== 'lobby' && !msg.state.joinOpen ? 'Locked out? Type your same name to get your seat back. New? Ask the host to tap &ldquo;Add a player&rdquo;.' : '';
      } else if (msg.t === 'state') {
        state = msg.state; me = msg.me;
        if (me) render();
      } else if (msg.t === 'famo') {
        onFamoResult(msg);
      } else if (msg.t === 'error') {
        toast(msg.error); SFX.play('error');
        if (msg.fatal) { $('joinMsg').textContent = msg.error; show('join'); }
        if (state && me) render();
      } else if (msg.t === 'left') {
        pid = null; me = null; token = null;
        try { localStorage.removeItem(LS_TOKEN); } catch (e) {}
        $('hostMenu').className = 'modal';
        show('join');
        $('joinMsg').textContent = 'You left the table.';
      }
    };
    ws.onclose = function () {
      $('conn').style.display = 'block';
      setTimeout(connect, retry);
      retry = Math.min(retry * 1.6, 5000);
    };
  }
  document.addEventListener('visibilitychange', function () {
    // phones often keep a dead socket after sleeping: always reconnect fresh
    if (document.hidden) { send({ t: 'hidden', hidden: true }); return; }
    if (!document.hidden) {
      retry = 800;
      if (ws) { ws.onclose = null; try { ws.close(); } catch (e) {} }
      connect();
    }
  });
  show('join');
  connect();
})();
