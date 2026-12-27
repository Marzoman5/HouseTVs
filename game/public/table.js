/* Famo! TV table. ES5 only: the TV runs Tizen 3 WebKit (about Chromium 47). */
(function () {
  'use strict';
  var CC = window.CC, esc = CC.esc;
  var W = 1920, H = 1080;
  var CX = 960, CY = 590, RX = 790, RY = 365;     // seat ellipse
  var PILE = { x: 840, y: 575 }, DISCARD = { x: 1080, y: 575 }; // pile centres
  var $ = function (id) { return document.getElementById(id); };
  var stage = $('stage');

  // ---- fit the 1920x1080 stage to whatever window we get ----------------------
  function fit() {
    var s = Math.min(window.innerWidth / W, window.innerHeight / H) || 1;
    stage.style.webkitTransform = 'scale(' + s + ')';
    stage.style.transform = 'scale(' + s + ')';
    stage.style.left = Math.max(0, (window.innerWidth - W * s) / 2) + 'px';
    stage.style.top = Math.max(0, (window.innerHeight - H * s) / 2) + 'px';
  }
  window.addEventListener('resize', fit);
  fit();

  // ring arrows
  (function () {
    var html = '';
    for (var i = 0; i < 6; i++) {
      var a = i * 60 * Math.PI / 180;
      var x = 300 + 297 * Math.cos(a) - 22, y = 300 + 297 * Math.sin(a) - 18;
      var rot = i * 60 + 180; // point along the clockwise tangent
      html += '<div class="arrow" style="left:' + x + 'px;top:' + y + 'px;-webkit-transform:rotate(' + rot + 'deg);transform:rotate(' + rot + 'deg)"></div>';
    }
    $('ringInner').innerHTML = html;
  })();

  // never play music while the table isn't on screen
  document.addEventListener('visibilitychange', function () { if (document.hidden) window.SFX.music(false); else if (window.__lastState) window.SFX.music(!!window.__lastState.music, window.__lastState.track); });

  // ---- sound: shared synth in sfx.js ---------------------------------------------
  var SFX = { };
  ['card', 'join', 'draw', 'deal', 'turn', 'skip', 'reverse', 'big', 'wild', 'famo', 'catch', 'oops', 'one', 'win'].forEach(function (n) {
    SFX[n] = function () { window.SFX.play(n); };
  });
  SFX.power = SFX.skip;

  // sparkles drifting up the background
  (function () {
    var h = '';
    for (var i = 0; i < 12; i++) {
      h += '<i style="left:' + Math.round(Math.random() * 1920) + 'px;-webkit-animation-duration:' + (9 + Math.random() * 10).toFixed(1) +
        's;animation-duration:' + (9 + Math.random() * 10).toFixed(1) + 's;-webkit-animation-delay:-' + (Math.random() * 15).toFixed(1) +
        's;animation-delay:-' + (Math.random() * 15).toFixed(1) + 's"></i>';
    }
    $('sparks').innerHTML = h;
  })();

  // ---- state ----------------------------------------------------------------------
  var state = null, lastSeq = 0, first = true;
  var seatPos = {};          // pid -> {x, y}
  var seatEls = {};          // pid -> element
  var history = [];          // recent discard tops for the messy pile
  var tilts = {};            // card id -> rotation
  var lastCounts = {};
  var lastTurn = null;

  function tilt(id) { if (!(id in tilts)) tilts[id] = Math.round(Math.random() * 30 - 15); return tilts[id]; }
  function seatColor(i) { return CC.SEAT[i % CC.SEAT.length]; }
  function nameOf(pid) {
    if (!state) return '';
    for (var i = 0; i < state.players.length; i++) if (state.players[i].id === pid) return state.players[i].name;
    return '';
  }
  function indexOf(pid) {
    for (var i = 0; i < state.players.length; i++) if (state.players[i].id === pid) return i;
    return 0;
  }

  // ---- seats -----------------------------------------------------------------------
  function layoutSeats() {
    var ps = state.players, n = ps.length;
    for (var i = 0; i < n; i++) {
      var step = 360 / Math.max(n, 1);
      // even counts: rotate half a step so no seat sits at the bottom centre (off-screen) or over the QR
      var a = (-90 + step * i + (n % 2 === 0 ? step / 2 : 0)) * Math.PI / 180;
      seatPos[ps[i].id] = { x: CX + RX * Math.cos(a), y: CY + RY * Math.sin(a) };
    }
  }

  function fanHTML(count) {
    var k = Math.min(count, 9), html = '';
    if (k === 0) return '';
    var spread = Math.min(70, 12 * (k - 1));
    for (var i = 0; i < k; i++) {
      var r = k === 1 ? 0 : -spread / 2 + spread * i / (k - 1);
      html += CC.backHTML().replace('class="card back"', 'class="card back" style="-webkit-transform:rotate(' + r + 'deg);transform:rotate(' + r + 'deg)"');
    }
    return html;
  }

  function renderSeats() {
    layoutSeats();
    var box = $('seats'), ps = state.players, seen = {};
    for (var i = 0; i < ps.length; i++) {
      var p = ps[i], el = seatEls[p.id];
      seen[p.id] = true;
      if (!el) {
        el = document.createElement('div');
        el.className = 'seat' + (first ? '' : ' new');
        el.innerHTML = '<div class="fan"></div><div class="spinring"></div><div class="avatar"><div class="order"></div><div class="init"></div><div class="count"></div></div>' +
          '<div class="famotag">FAMO!</div>' +
          '<div class="name"></div><div class="tag"></div>';
        box.appendChild(el);
        seatEls[p.id] = el;
        (function (e) { setTimeout(function () { e.className = e.className.replace(' new', ''); }, 700); })(el);
      }
      var pos = seatPos[p.id];
      el.style.left = Math.round(pos.x) + 'px';
      el.style.top = Math.round(pos.y - 70) + 'px';
      var av = el.querySelector('.avatar');
      av.style.backgroundColor = seatColor(i);
      el.querySelector('.order').textContent = i + 1;
      el.querySelector('.init').innerHTML = esc((p.name.charAt(0) || '?').toUpperCase());
      el.querySelector('.name').innerHTML = esc(p.name);
      var tag = '';
      if (!p.connected) tag = 'away';
      else if (state.phase === 'lobby' && p.id === state.hostId) tag = 'host';
      else if (p.wins) tag = p.wins + (p.wins === 1 ? ' win' : ' wins');
      el.querySelector('.tag').textContent = tag;

      var inGame = state.phase !== 'lobby';
      var cnt = el.querySelector('.count');
      cnt.style.display = inGame ? 'block' : 'none';
      if (inGame) {
        cnt.textContent = p.count;
        cnt.className = 'count' + (p.count === 1 ? ' one' : '');
        if (lastCounts[p.id] !== undefined && lastCounts[p.id] !== p.count) bump(cnt);
        el.querySelector('.fan').innerHTML = fanHTML(p.count);
      } else {
        el.querySelector('.fan').innerHTML = '';
      }
      lastCounts[p.id] = p.count;
      el.querySelector('.famotag').style.display = p.called && state.phase === 'playing' ? 'block' : 'none';

      var cls = 'seat';
      if (state.turn === p.id) cls += ' active';
      if (!p.connected) cls += ' away';
      if (state.phase === 'over' && state.winner === p.id) cls += ' winner';
      if (el.className.indexOf(' new') >= 0) cls += ' new';
      el.className = cls;
    }
    for (var id in seatEls) {
      if (!seen[id]) { box.removeChild(seatEls[id]); delete seatEls[id]; delete seatPos[id]; }
    }
  }

  function bump(el) {
    el.className += ' bump';
    setTimeout(function () { el.className = el.className.replace(' bump', ''); }, 260);
  }

  // ---- centre --------------------------------------------------------------------------
  function renderCenter() {
    var top = state.top;
    if (top && (!history.length || history[history.length - 1].id !== top.id)) {
      history.push(top);
      if (history.length > 5) history.shift();
    }
    var html = '';
    for (var i = 0; i < history.length; i++) {
      var c = history[i], r = i === history.length - 1 ? tilt(c.id) / 3 : tilt(c.id);
      var isTop = i === history.length - 1;
      html += CC.cardHTML(c, isTop ? 'top' : '').replace('<div class="card', '<div style="-webkit-transform:rotate(' + r + 'deg);transform:rotate(' + r + 'deg)" class="card');
    }
    $('discard').innerHTML = html;

    var pileHtml = '', depth = Math.min(6, Math.ceil((state.pile || 0) / 15));
    for (var k = 0; k < depth; k++) {
      pileHtml += CC.backHTML().replace('class="card back"', 'class="card back" style="left:' + (-k * 3) + 'px;top:' + (-k * 3) + 'px"');
    }
    $('pile').innerHTML = pileHtml;
    $('pileCount').textContent = state.pile ? state.pile + ' left' : '';

    var col = state.color;
    // table felt tinted with the active colour: plain gradients, no blur (the TV can't afford blur)
    if (col && $('glow').getAttribute('data-c') !== col) {
      var h = CC.HEX[col], r = parseInt(h.substr(1, 2), 16), g = parseInt(h.substr(3, 2), 16), b = parseInt(h.substr(5, 2), 16);
      var rgb = r + ',' + g + ',' + b;
      $('ringInner').style.borderColor = 'rgba(' + rgb + ',0.75)';
      $('lamp').style.background = 'radial-gradient(ellipse at 50% 50%, rgba(' + rgb + ',0.28) 0%, rgba(' + rgb + ',0) 65%)';
      $('glow').setAttribute('data-c', col);
    }
    $('glow').style.opacity = col ? 1 : 0;
    $('colorTag').innerHTML = col ? '<span style="color:' + CC.HEX[col] + '">' + CC.NAMES[col] + '</span>' : '';
    $('ring').className = state.dir === -1 ? 'ccw' : '';
  }

  // ---- banner ------------------------------------------------------------------------
  function renderBanner() {
    var b = $('banner'), ps = state.players;
    if (state.phase === 'lobby') {
      var host = nameOf(state.hostId);
      if (ps.length === 0) b.innerHTML = 'Grab your phones!';
      else if (ps.length === 1) b.innerHTML = 'Waiting for one more player&hellip;';
      else b.innerHTML = '<span class="who" style="color:' + seatColor(indexOf(state.hostId)) + '">' + esc(host) + '</span> taps START';
    } else if (state.phase === 'playing') {
      var i = indexOf(state.turn);
      b.innerHTML = '<span class="who" style="color:' + seatColor(i) + '">' + esc(nameOf(state.turn)) + '</span>&rsquo;s turn';
    } else {
      b.innerHTML = '';
    }
  }

  // ---- animations ------------------------------------------------------------------------
  function burst(color) {
    var b = document.createElement('div');
    b.className = 'burst';
    b.style.borderColor = color;
    b.style.left = (DISCARD.x - 150) + 'px'; b.style.top = (DISCARD.y - 150) + 'px';
    $('fx').appendChild(b);
    setTimeout(function () { if (b.parentNode) b.parentNode.removeChild(b); }, 800);
  }
  function sweep(color) {
    var w = $('sweep');
    w.style.backgroundColor = color;
    w.className = '';
    void w.offsetWidth;
    w.className = 'go';
  }
  function fly(html, from, to, rot, delay, size) {
    setTimeout(function () {
      var d = document.createElement('div');
      d.className = 'flyer';
      if (size) d.style.fontSize = size + 'px';
      d.innerHTML = html;
      var fs = size || 32, w = 5 * fs, h = 7.5 * fs;
      d.style.left = (from.x - w / 2) + 'px';
      d.style.top = (from.y - h / 2) + 'px';
      $('fx').appendChild(d);
      setTimeout(function () {
        var t = 'translate(' + (to.x - from.x) + 'px,' + (to.y - from.y) + 'px) rotate(' + ((rot || 0) + (size ? 0 : 360)) + 'deg)';
        d.style.webkitTransform = t; d.style.transform = t;
      }, 30);
      setTimeout(function () { if (d.parentNode) d.parentNode.removeChild(d); }, 650);
    }, delay || 0);
  }

  var ovTimer = null;
  function announce(big, small, color, extraCls) {
    var o = $('overlay');
    $('ovBig').innerHTML = big;
    $('ovBig').style.color = color || '#fff';
    $('ovBig').setAttribute('data-c', color || '#fff');
    $('ovSmall').innerHTML = small || '';
    o.className = '';
    void o.offsetWidth; // restart the animation
    o.className = 'show' + (extraCls ? ' ' + extraCls : '');
    clearTimeout(ovTimer);
    ovTimer = setTimeout(function () { o.className = ''; }, 2000);
  }
  function quake() {
    stage.className = '';
    void stage.offsetWidth;
    stage.className = 'quake';
    setTimeout(function () { stage.className = ''; }, 520);
  }
  function seatFx(pid, cls, html, ms) {
    var el = seatEls[pid];
    if (!el) return;
    if (cls) { el.className += ' ' + cls; setTimeout(function () { el.className = el.className.replace(' ' + cls, ''); }, 520); }
    if (html) {
      var d = document.createElement('div');
      d.innerHTML = html;
      var node = d.firstChild;
      el.appendChild(node);
      setTimeout(function () { if (node.parentNode) node.parentNode.removeChild(node); }, ms || 1700);
    }
  }
  function drawFly(pid, n, delay) {
    var to = seatPos[pid];
    if (!to) return;
    for (var i = 0; i < n; i++) fly(CC.backHTML(), PILE, to, 0, (delay || 0) + i * 140, 20);
  }

  var SKIP_ICON = '<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="36" fill="none" stroke="currentColor" stroke-width="12"/><line x1="24" y1="76" x2="76" y2="24" stroke="currentColor" stroke-width="12" stroke-linecap="round"/></svg>';
  var REV_ICON = '<svg viewBox="0 0 100 100"><path d="M20 40 A30 30 0 0 1 74 30" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><polygon points="62,14 90,30 64,46" fill="currentColor"/><path d="M80 60 A30 30 0 0 1 26 70" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><polygon points="38,86 10,70 36,54" fill="currentColor"/></svg>';

  function animate(ev) {
    var who = esc(nameOf(ev.pid));
    var tgt = ev.target ? esc(nameOf(ev.target)) : '';
    var col = ev.color ? CC.HEX[ev.color] : '#fff';
    var from = seatPos[ev.pid];
    if (ev.card && from) {
      fly(CC.cardHTML(ev.card), from, DISCARD, tilt(ev.card.id) / 3);
      setTimeout(function () { burst(col); }, 520);
    }

    switch (ev.type) {
      case 'join':
        SFX.join();
        if (ev.midGame) { announce('HI!', who + ' joined the game', '#16b864'); drawFly(ev.pid, 7, 600); }
        break;
      case 'order': SFX.draw(); break;
      case 'famo-call':
        SFX.famo();
        announce('FAMO!', who + ' is on one card!', '#ff3d6e', 'famo');
        seatFx(ev.pid, 'shake', null);
        break;
      case 'famo-ready':
        SFX.one();
        seatFx(ev.pid, null, '<div class="bubble">READY&hellip;</div>', 2200);
        break;
      case 'famo-catch':
        SFX['catch']();
        announce('CAUGHT!', who + ' caught ' + tgt + '! +' + (ev.drew || 1), '#ff9f1a'); quake();
        seatFx(ev.target, 'shake', '<div class="stamp">+' + (ev.drew || 1) + '</div>'); drawFly(ev.target, ev.drew || 1, 300);
        break;
      case 'famo-false':
        SFX.oops();
        announce('OOPS!', who + ' yelled FAMO for nothing! +' + (ev.drew || 1), '#b78cff');
        seatFx(ev.pid, 'shake', '<div class="stamp">+' + (ev.drew || 1) + '</div>'); drawFly(ev.pid, ev.drew || 1, 300);
        break;
      case 'start':
        SFX.wild();
        announce('GO!', esc(nameOf(ev.pid)) + ' goes first', '#ffd84d');
        for (var i = 0; i < state.players.length; i++) drawFly(state.players[i].id, 3, i * 60);
        break;
      case 'play': SFX.card(); break;
      case 'draw': SFX.draw(); drawFly(ev.pid, 1, 0); break;
      case 'skip':
        SFX.power();
        setTimeout(function () { announce(SKIP_ICON, tgt + ' is skipped!', col); seatFx(ev.target, 'shake', '<div class="stamp">SKIP</div>'); }, 350);
        break;
      case 'reverse':
        SFX.power();
        setTimeout(function () { announce(REV_ICON, 'Reverse! Play goes the other way', col, 'spin'); }, 350);
        break;
      case 'draw2':
        SFX.big();
        setTimeout(function () {
          announce('+2', tgt + ' draws 2 and is skipped!', col); quake();
          seatFx(ev.target, 'shake', '<div class="stamp">+2</div>'); drawFly(ev.target, ev.drew || 2, 500);
        }, 350);
        break;
      case 'wild4':
        SFX.big();
        setTimeout(function () {
          sweep(col); announce('+4', tgt + ' draws 4! Colour is now <b style="color:' + col + '">' + CC.NAMES[ev.color] + '</b>', col); quake();
          seatFx(ev.target, 'shake', '<div class="stamp">+4</div>'); drawFly(ev.target, ev.drew || 4, 500);
        }, 350);
        break;
      case 'wild':
        SFX.wild();
        setTimeout(function () { sweep(col); announce(CC.NAMES[ev.color] + '!', who + ' changed the colour', col); }, 350);
        break;
      case 'reshuffle': announce('SHUFFLE', 'The pile was reshuffled', '#5cc2ff'); break;
      case 'win': SFX.win(); break;
    }
    if (ev.lastCard && ev.called) {
      setTimeout(function () { SFX.famo(); announce('FAMO!', who + ' called it early!', '#ff3d6e', 'famo'); }, 900);
    } else if (ev.lastCard) {
      setTimeout(function () { SFX.one(); }, 700);
    }
  }

  // ---- winner ----------------------------------------------------------------------------
  function renderWinner(animateIn) {
    var box = $('winner');
    if (state.phase !== 'over') { box.style.display = 'none'; $('confetti').innerHTML = ''; return; }
    var ps = state.players.slice().sort(function (a, b) { return a.count - b.count; });
    var wname = nameOf(state.winner);
    $('winTitle').innerHTML = esc(wname || 'Game over') + (wname ? ' wins!' : '');
    $('winSub').innerHTML = 'Round ' + state.round + ' &middot; cards left';
    var rows = '';
    for (var i = 0; i < ps.length; i++) {
      rows += '<div class="row' + (i === 0 ? ' first' : '') + '">' + (i + 1) + '. ' + esc(ps[i].name) +
        '<span class="r">' + ps[i].count + ' cards &middot; ' + ps[i].wins + (ps[i].wins === 1 ? ' win' : ' wins') + '</span></div>';
    }
    $('winBoard').innerHTML = rows;
    $('winHint').innerHTML = esc(nameOf(state.hostId)) + ' can tap PLAY AGAIN on their phone';
    box.style.display = 'block';
    if (animateIn) confetti();
  }
  function confetti() {
    var c = $('confetti'), html = '', cols = ['#ff3d6e', '#ffc21a', '#1ed67a', '#3b7bff', '#fff', '#b78cff'];
    for (var i = 0; i < 60; i++) {
      var x = Math.random() * 1920, d = 2.5 + Math.random() * 3, delay = Math.random() * 2.5;
      html += '<i style="left:' + x + 'px;background:' + cols[i % cols.length] + ';-webkit-animation-duration:' + d + 's;animation-duration:' + d +
        's;-webkit-animation-delay:' + delay + 's;animation-delay:' + delay + 's"></i>';
    }
    c.innerHTML = html;
  }

  // ---- main render ----------------------------------------------------------------------
  var qrLoaded = false;
  function render(s) {
    var prev = state;
    state = s;
    if (!qrLoaded) { $('qr').src = $('qr2').src = '/game/qr.svg?_=' + Date.now(); qrLoaded = true; }
    $('url').innerHTML = esc(s.joinUrl.replace(/^http:\/\//, '')) +
      (s.players.length ? ' &middot; ' + s.players.length + ' joined' : ' &middot; 2 to 10 players');
    var lobby = s.phase === 'lobby';
    $('lobby').style.display = lobby ? 'block' : 'none';
    $('lobbyHint').innerHTML = lobby ? (s.players.length ? s.players.length + ' joined &middot; up to 10 players' : '2 to 10 players') : '';
    $('center').style.display = lobby ? 'none' : 'block';
    $('qrPanel').style.display = !lobby && s.joinOpen ? 'block' : 'none';
    $('qrPanelUrl').textContent = s.joinUrl.replace(/^http:\/\//, '');
    window.SFX.music(!!s.music && !document.hidden, s.track);
    var tc = 'theme-' + (s.theme || 'classic');
    if (document.body.className !== tc) document.body.className = tc;
    $('ring').style.opacity = s.phase === 'playing' ? 1 : 0;
    $('roundTag').textContent = s.round ? 'Round ' + s.round : '';
    if (lobby || (prev && prev.round !== s.round)) { history = []; }

    renderSeats();
    if (!lobby) renderCenter();
    renderBanner();

    var ev = s.event;
    var fresh = ev && ev.seq > lastSeq && !first;
    if (ev) lastSeq = ev.seq;
    if (fresh) animate(ev);
    renderWinner(fresh && ev.type === 'win');
    if (!first && s.turn && s.turn !== lastTurn && !(fresh && ev.type !== 'play' && ev.type !== 'draw' && ev.type !== 'pass')) SFX.turn();
    lastTurn = s.turn;
    first = false;
  }

  // ---- connection ---------------------------------------------------------------------------
  var ws = null, retry = 1000;
  function connect() {
    try { ws = new WebSocket('ws://' + location.host + '/game/ws'); } catch (e) { setTimeout(connect, retry); return; }
    ws.onopen = function () { retry = 1000; $('offline').style.display = 'none'; ws.send(JSON.stringify({ t: 'tv' })); };
    ws.onmessage = function (m) {
      var msg;
      try { msg = JSON.parse(m.data); } catch (e) { return; }
      if (msg.t === 'state') { window.__lastState = msg.state; render(msg.state); }
    };
    ws.onclose = function () {
      $('offline').style.display = 'block';
      first = true; // don't replay animations on reconnect
      setTimeout(connect, retry);
      retry = Math.min(retry * 2, 8000);
    };
  }
  connect();
})();
