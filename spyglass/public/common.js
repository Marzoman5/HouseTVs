/* Spyglass shared bits for TV and phones. ES5 (the TV runs Tizen 3 WebKit, about Chromium 47). */
(function (root) {
  'use strict';
  var TEAM = {
    a: { name: 'EMBER', color: '#ff6b45', dark: '#c2391a', light: '#ffb199' },
    b: { name: 'TIDE', color: '#1fb8c9', dark: '#0d7f8f', light: '#8fe6ef' }
  };
  // simple emblems: a flame for Ember, a wave for Tide, a cross for the trap
  var ICON = {
    a: '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M12 2c1 3.5-1.5 5.2-2.8 7C7.8 11 7 12.6 7 14.6 7 18 9.3 21 12.4 21c3.2 0 5.6-2.6 5.6-6 0-2.4-1.1-4.2-2.6-5.6.1 1.6-.4 2.9-1.6 3.6.4-3.8-.8-7.2-1.8-10.6z"/></svg>',
    b: '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M2 15.5c2.2 0 2.9-1.6 5-1.6s2.8 1.6 5 1.6 2.9-1.6 5-1.6 2.8 1.6 5 1.6V19c-2.2 0-2.9-1.6-5-1.6s-2.8 1.6-5 1.6-2.9-1.6-5-1.6-2.8 1.6-5 1.6zM2 9.3c2.2 0 2.9-1.6 5-1.6s2.8 1.6 5 1.6 2.9-1.6 5-1.6 2.8 1.6 5 1.6v3.4c-2.2 0-2.9-1.6-5-1.6s-2.8 1.6-5 1.6-2.9-1.6-5-1.6-2.8 1.6-5 1.6z"/></svg>',
    x: '<svg viewBox="0 0 24 24"><path fill="currentColor" d="M5.6 3.5 12 9.9l6.4-6.4 2.1 2.1L14.1 12l6.4 6.4-2.1 2.1L12 14.1l-6.4 6.4-2.1-2.1L9.9 12 3.5 5.6z"/></svg>',
    n: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="4" fill="currentColor"/><path fill="currentColor" d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7z"/></svg>',
    lens: '<svg viewBox="0 0 24 24"><circle cx="10" cy="10" r="6.5" fill="none" stroke="currentColor" stroke-width="2.6"/><path d="M15 15l6 6" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>'
  };
  function esc(s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  root.SG = { TEAM: TEAM, ICON: ICON, esc: esc };
})(window);
