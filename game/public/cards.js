/* Famo! card HTML. ES5 only (the TV runs an old WebKit). Shared by TV and phone. */
(function (root) {
  'use strict';
  var HEX = { red: '#e8304f', yellow: '#ffb81f', green: '#19b464', blue: '#2f6bff', wild: '#2a2445' };
  var NAMES = { red: 'RED', yellow: 'YELLOW', green: 'GREEN', blue: 'BLUE' };

  var SKIP = '<svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="36" fill="none" stroke="currentColor" stroke-width="14"/>' +
    '<line x1="24" y1="76" x2="76" y2="24" stroke="currentColor" stroke-width="14" stroke-linecap="round"/></svg>';
  var REVERSE = '<svg viewBox="0 0 100 100"><path d="M20 40 A30 30 0 0 1 74 30" fill="none" stroke="currentColor" stroke-width="12" stroke-linecap="round"/>' +
    '<polygon points="62,14 90,30 64,46" fill="currentColor"/>' +
    '<path d="M80 60 A30 30 0 0 1 26 70" fill="none" stroke="currentColor" stroke-width="12" stroke-linecap="round"/>' +
    '<polygon points="38,86 10,70 36,54" fill="currentColor"/></svg>';
  var WILDGEM = '<svg class="wildgem" viewBox="0 0 100 100">' +
    '<g transform="rotate(45 50 50)">' +
    '<path d="M18 50 V26 A8 8 0 0 1 26 18 H50 V50 Z" fill="' + HEX.red + '"/>' +
    '<path d="M50 18 H74 A8 8 0 0 1 82 26 V50 H50 Z" fill="' + HEX.yellow + '"/>' +
    '<path d="M82 50 V74 A8 8 0 0 1 74 82 H50 V50 Z" fill="' + HEX.green + '"/>' +
    '<path d="M50 82 H26 A8 8 0 0 1 18 74 V50 H50 Z" fill="' + HEX.blue + '"/>' +
    '<rect x="18" y="18" width="64" height="64" rx="8" fill="none" stroke="#fff" stroke-width="5"/></g></svg>';

  function symbol(value) {
    if (value === 'skip') return SKIP;
    if (value === 'reverse') return REVERSE;
    if (value === 'draw2') return '<span class="num">+2</span>';
    return '<span class="num">' + value + '</span>';
  }
  function cornerText(value) {
    if (value === 'skip') return SKIP;
    if (value === 'reverse') return REVERSE;
    if (value === 'draw2') return '+2';
    if (value === 'wild4') return '+4';
    if (value === 'wild') return '&#9733;';
    return value;
  }

  function cardHTML(card, extraClass) {
    var cls = 'card ' + card.color + (extraClass ? ' ' + extraClass : '');
    var body;
    if (card.color === 'wild') {
      body = WILDGEM + (card.value === 'wild4' ? '<div class="plus4">+4</div>' : '');
    } else {
      body = '<div class="gem"></div><div class="mid">' + symbol(card.value) + '</div>';
    }
    return '<div class="' + cls + '" data-id="' + (card.id || '') + '">' +
      '<div class="shine"></div>' + body +
      '<div class="corner tl">' + cornerText(card.value) + '</div>' +
      '<div class="corner br">' + cornerText(card.value) + '</div></div>';
  }

  function backHTML(extraClass) {
    return '<div class="card back' + (extraClass ? ' ' + extraClass : '') + '"><div class="shine"></div>' +
      '<div class="ring"></div><div class="logo"><b class="c1">FA</b><b class="c2">MO!</b></div></div>';
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  // Seat colours for player avatars (separate from card colours)
  var SEAT = ['#ff6b9a', '#ffb347', '#7bdc65', '#4fc3ff', '#b78cff', '#ff7b54', '#45e0c8', '#f9e04b', '#e07bff', '#8fa8ff'];

  root.CC = { cardHTML: cardHTML, backHTML: backHTML, HEX: HEX, NAMES: NAMES, esc: esc, SEAT: SEAT };
})(window);
