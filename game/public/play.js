/* Famo! phone controller. Your hand lives only here; the TV sees just the count. */
(function () {
  'use strict';
  var CC = window.CC, esc = CC.esc;
  var $ = function (id) { return document.getElementById(id); };
  var LS_PID = 'famo_pid', LS_NAME = 'famo_name';
  var ws = null, retry = 800, state = null, me = null, pid = null, lastSeq = 0, wasMyTurn = false;
  var pendingWild = null, handIds = {}, firstHand = true, playingId = null;

  try { pid = localStorage.getItem(LS_PID); $('name').value = localStorage.getItem(LS_NAME) || ''; } catch (e) {}

  $('joinCards').innerHTML = CC.cardHTML({ color: 'red', value: '7' }) + CC.cardHTML({ color: 'yellow', value: 'reverse' }) +
    CC.cardHTML({ color: 'green', value: 'draw2' }) + CC.cardHTML({ color: 'wild', value: 'wild4' });

  function show(id) {
    var s = document.querySelectorAll('.screen');
    for (var i = 0; i < s.length; i++) s[i].className = 'screen' + (s[i].id === id ? ' on' : '');
  }
  var toastT = null;
  function toast(msg, color) {
    var t = $('toast');
    t.textContent = msg;
    t.style.background = color || '#ff3d6e';
    t.className = 'on';
    clearTimeout(toastT);
    toastT = setTimeout(function () { t.className = ''; }, 2600);
  }
  function buzz(p) { try { if (navigator.vibrate) navigator.vibrate(p); } catch (e) {} }
  function send(o) { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
  function idx(id) { for (var i = 0; i < state.players.length; i++) if (state.players[i].id === id) return i; return 0; }
  function nm(id) { for (var i = 0; i < state.players.length; i++) if (state.players[i].id === id) return state.players[i].name; return ''; }

  // ---- join ---------------------------------------------------------------------
  $('joinForm').addEventListener('submit', function (e) {
    e.preventDefault();
    var n = $('name').value.trim();
    if (!n) { $('name').focus(); toast('Type your name first'); return; }
    try { localStorage.setItem(LS_NAME, n); } catch (err) {}
    $('name').blur();
    send({ t: 'join', name: n });
  });

  // ---- lobby --------------------------------------------------------------------
  $('startBtn').onclick = function () { send({ t: 'start' }); buzz(30); };
  $('leaveBtn').onclick = function () { if (confirm('Leave the table?')) send({ t: 'leave' }); };
  $('againBtn').onclick = function () { send({ t: 'lobby' }); buzz(30); };

  function renderLobby() {
    var html = '';
    for (var i = 0; i < state.players.length; i++) {
      var p = state.players[i];
      html += '<li><span class="dot" style="background:' + CC.SEAT[i % 10] + '">' + (i + 1) + '</span><span class="nm">' + esc(p.name) + '</span>' +
        (p.id === state.hostId ? '<span class="tg">host</span>' : '') + (p.id === pid ? '<span class="tg">(you)</span>' : '') +
        (me.isHost && p.id !== pid ? '<button class="kick" data-k="' + p.id + '">remove</button>' : '') + '</li>';
    }
    $('lobbyList').innerHTML = html;
    $('youAre').innerHTML = 'Hi ' + esc(nm(pid)) + '!';
    var n = state.players.length;
    $('startBtn').style.display = me.isHost ? 'block' : 'none';
    $('startBtn').disabled = n < 2;
    $('startBtn').textContent = n < 2 ? 'WAITING FOR PLAYERS' : 'START GAME (' + n + ' players)';
    $('lobbyWait').innerHTML = me.isHost ? (n < 2 ? 'Get someone else to scan the QR code on the TV' : 'Everyone in? Tap start!')
      : 'Waiting for ' + esc(nm(state.hostId)) + ' to start&hellip;';
  }
  $('lobbyList').addEventListener('click', function (e) {
    var k = e.target.getAttribute('data-k');
    if (k && confirm('Remove ' + nm(k) + ' from the table?')) send({ t: 'kick', target: k });
  });

  // ---- game ---------------------------------------------------------------------
  function cardSize(n) {
    var w = Math.min(window.innerWidth, 560) - 20;
    var perRow = n <= 8 ? 4 : n <= 15 ? 5 : 6;
    var cw = w / perRow - 8;
    return Math.max(10, Math.min(24, cw / 5));
  }

  function renderGame() {
    var myTurn = state.turn === pid;
    var top = state.top;
    $('topCard').innerHTML = (top ? CC.cardHTML(top) : '') + '<div class="ring" style="border-color:' + (CC.HEX[state.color] || 'transparent') + '"></div>';

    var st = $('status');
    st.className = myTurn ? 'mine' : '';
    if (myTurn) {
      $('statusMain').textContent = me.drawnCardId ? 'Play it or keep it' : 'Your turn!';
      $('statusSub').innerHTML = me.drawnCardId ? 'You drew a card you can play' :
        (me.playable.length ? 'Tap a glowing card' : 'No match &mdash; draw a card') +
        ' &middot; colour is <b style="color:' + CC.HEX[state.color] + '">' + CC.NAMES[state.color] + '</b>';
    } else {
      $('statusMain').innerHTML = esc(nm(state.turn)) + '&rsquo;s turn';
      $('statusSub').innerHTML = 'Colour is <b style="color:' + CC.HEX[state.color] + '">' + CC.NAMES[state.color] + '</b> &middot; ' + me.hand.length + ' cards in your hand';
    }
    $('bg').className = myTurn ? 'turn' : '';

    // others strip, in seat order starting after me
    var html = '', n = state.players.length, start = idx(pid);
    for (var k = 0; k < n; k++) {
      var i = (start + k) % n, p = state.players[i];
      html += '<div class="o' + (p.id === state.turn ? ' now' : '') + (p.id === pid ? ' me' : '') + '"><span class="dot" style="background:' + CC.SEAT[i % 10] + '">' +
        esc(p.name.charAt(0).toUpperCase()) + '</span>' + (p.id === pid ? 'You' : esc(p.name)) +
        '<span class="n' + (p.count === 1 ? ' one' : '') + '">' + p.count + '</span></div>';
    }
    $('others').innerHTML = html;

    // hand
    var ok = {}, i2;
    for (i2 = 0; i2 < me.playable.length; i2++) ok[me.playable[i2]] = true;
    var fs = cardSize(me.hand.length), h = '', newIds = {};
    for (i2 = 0; i2 < me.hand.length; i2++) {
      var c = me.hand[i2];
      newIds[c.id] = true;
      var cls = 'slot ' + (ok[c.id] ? 'ok' : 'no') + (c.id === me.drawnCardId ? ' drawn' : '') + (!firstHand && !handIds[c.id] ? ' newcard' : '');
      h += '<div class="' + cls + '" data-id="' + c.id + '" style="font-size:' + fs + 'px">' + CC.cardHTML(c) + '</div>';
    }
    handIds = newIds;
    firstHand = false;
    var hand = $('hand');
    hand.innerHTML = h;
    hand.className = myTurn ? 'myturn' : '';
    var cards = hand.querySelectorAll('.card');
    for (i2 = 0; i2 < cards.length; i2++) cards[i2].style.fontSize = fs + 'px';

    $('drawBtn').style.display = myTurn && !me.drawnCardId ? 'block' : 'none';
    $('keepBtn').style.display = myTurn && me.drawnCardId ? 'block' : 'none';
    if (myTurn && !wasMyTurn) buzz([60, 60, 60]);
    wasMyTurn = myTurn;
  }

  $('hand').addEventListener('click', function (e) {
    var el = e.target;
    while (el && el !== this && !(el.className && String(el.className).indexOf('slot') === 0)) el = el.parentNode;
    if (!el || el === this) return;
    var id = el.getAttribute('data-id');
    if (state.turn !== pid) { toast('Wait for your turn', '#5a4fa8'); return; }
    if (me.playable.indexOf(id) < 0) { toast(me.drawnCardId ? 'You can only play the card you drew' : "That card doesn't match"); buzz(120); return; }
    var card = null;
    for (var i = 0; i < me.hand.length; i++) if (me.hand[i].id === id) card = me.hand[i];
    if (card && card.color === 'wild') { pendingWild = { id: id, el: el }; $('picker').className = 'on'; return; }
    playCard(id, null, el);
  });
  function playCard(id, color, el) {
    if (el) el.className += ' fly';
    playingId = id;
    buzz(25);
    send({ t: 'play', cardId: id, color: color });
  }
  var sws = document.querySelectorAll('.sw');
  for (var s = 0; s < sws.length; s++) {
    sws[s].onclick = function () {
      $('picker').className = '';
      if (pendingWild) playCard(pendingWild.id, this.getAttribute('data-c'), pendingWild.el);
      pendingWild = null;
    };
  }
  $('pickCancel').onclick = function () { $('picker').className = ''; pendingWild = null; };
  $('drawBtn').onclick = function () { send({ t: 'draw' }); buzz(25); };
  $('keepBtn').onclick = function () { send({ t: 'keep' }); };

  // ---- over ---------------------------------------------------------------------
  function renderOver() {
    var won = state.winner === pid;
    $('overEmoji').innerHTML = won ? '&#127942;' : '&#127881;';
    $('overTitle').innerHTML = won ? 'You won!' : esc(nm(state.winner)) + ' won!';
    var mine = 0;
    for (var i = 0; i < state.players.length; i++) if (state.players[i].id === pid) mine = state.players[i].wins;
    $('overSub').innerHTML = 'You have ' + mine + (mine === 1 ? ' win' : ' wins') + ' tonight';
    $('againBtn').style.display = me.isHost ? 'block' : 'none';
    $('overWait').innerHTML = me.isHost ? '' : 'Waiting for ' + esc(nm(state.hostId)) + ' to start the next round&hellip;';
    if (won && state.event && state.event.seq !== lastSeq) buzz([100, 50, 100, 50, 300]);
  }

  // ---- events on the phone --------------------------------------------------------------
  function phoneEvent(ev) {
    if (ev.type === 'draw2' || ev.type === 'wild4') {
      if (ev.target === pid) { toast(nm(ev.pid) + ' hit you with +' + (ev.type === 'draw2' ? 2 : 4) + '!'); buzz([200, 80, 200]); }
    } else if (ev.type === 'skip' && ev.target === pid) { toast(nm(ev.pid) + ' skipped you!'); buzz(200); }
    else if (ev.type === 'start') { firstHand = true; toast("Let's go! Look at the TV", '#16b864'); }
  }

  function render() {
    if (!me) return;
    var ev = state.event;
    if (ev && ev.seq > lastSeq) { if (lastSeq) phoneEvent(ev); }
    if (state.phase === 'lobby') { show('lobby'); renderLobby(); firstHand = true; }
    else if (state.phase === 'playing') { show('game'); renderGame(); }
    else { show('over'); renderOver(); }
    if (ev) lastSeq = ev.seq;
  }

  // ---- connection -------------------------------------------------------------------------
  function connect() {
    ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/game/ws');
    ws.onopen = function () {
      retry = 800;
      $('conn').style.display = 'none';
      if (pid) send({ t: 'join', pid: pid });
      else show('join');
    };
    ws.onmessage = function (m) {
      var msg;
      try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.t === 'you') {
        pid = msg.pid;
        try { localStorage.setItem(LS_PID, pid); } catch (e) {}
      } else if (msg.t === 'need-name') {
        pid = null; me = null;
        try { localStorage.removeItem(LS_PID); } catch (e) {}
        show('join');
        $('joinMsg').innerHTML = msg.state && msg.state.phase !== 'lobby' ? 'A round is on right now &mdash; you can join when it ends.' : '';
      } else if (msg.t === 'state') {
        state = msg.state; me = msg.me;
        if (!me) return;
        render();
      } else if (msg.t === 'error') {
        toast(msg.error);
        if (msg.fatal) { $('joinMsg').textContent = msg.error; show('join'); }
        if (playingId) { playingId = null; if (state && me) render(); }
      } else if (msg.t === 'left') {
        pid = null; me = null;
        try { localStorage.removeItem(LS_PID); } catch (e) {}
        show('join');
      }
    };
    ws.onclose = function () {
      $('conn').style.display = 'block';
      setTimeout(connect, retry);
      retry = Math.min(retry * 1.6, 5000);
    };
  }
  // phones suspend pages: reconnect immediately when it comes back
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && (!ws || ws.readyState > 1)) { retry = 800; connect(); }
  });
  show('join');
  connect();
})();
