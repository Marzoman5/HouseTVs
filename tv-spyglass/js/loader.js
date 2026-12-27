/* Spyglass TV loader (ES5, Chromium 47).
   The game table itself is served by the PC, so game updates don't need a reinstall.
   This page keeps the screensaver off, waits for the server, then shows /table. */
(function () {
  'use strict';
  var frame = document.getElementById('table');
  var wait = document.getElementById('wait');
  var msg = document.getElementById('msg');
  document.getElementById('addr').textContent = GAME_SERVER;

  // Size the frame in pixels too: on the TV, percentage sizing left it at 300x150.
  function fit() {
    frame.style.position = 'absolute'; frame.style.left = '0'; frame.style.top = '0';
    frame.style.border = '0';
    frame.style.width = window.innerWidth + 'px';
    frame.style.height = window.innerHeight + 'px';
  }
  fit();
  window.addEventListener('resize', fit);

  try {
    webapis.appcommon.setScreenSaver(webapis.appcommon.AppCommonScreenSaverState.SCREEN_SAVER_OFF);
  } catch (e) {}

  var shown = false, tries = 0;
  function ping(cb) {
    var x = new XMLHttpRequest();
    x.open('GET', GAME_SERVER + '/spyglass/ping?_=' + Date.now(), true);
    x.timeout = 4000;
    x.onload = function () { cb(x.status === 200); };
    x.onerror = x.ontimeout = function () { cb(false); };
    x.send();
  }
  function check() {
    ping(function (ok) {
      if (ok && !shown) {
        shown = true;
        frame.src = GAME_SERVER + '/spyglass/table';
        frame.style.display = 'block';
        wait.style.display = 'none';
      } else if (!ok && shown) {
        shown = false;              // server went away: show the waiting screen again
        frame.style.display = 'none';
        frame.src = 'about:blank';
        wait.style.display = 'block';
      }
      if (!ok) {
        tries++;
        msg.textContent = 'Waiting for the game server' + (tries > 3 ? ' (is the HouseTVs PC on?)' : '\u2026');
      }
      setTimeout(check, shown ? 10000 : 3000);
    });
  }
  check();

  // Leaving the app (Home, another app, TV input) quits it: a Tizen web app otherwise keeps
  // running in the background and its music would play over normal TV.
  function quit() {
    try { frame.src = 'about:blank'; } catch (e) {}
    try { tizen.application.getCurrentApplication().exit(); } catch (e) {}
  }
  document.addEventListener('visibilitychange', function () { if (document.hidden) quit(); });
  document.addEventListener('webkitvisibilitychange', function () { if (document.webkitHidden) quit(); });

  // Back/Return exits the app (if anyone ever has a remote)
  document.addEventListener('keydown', function (e) {
    if (e.keyCode === 10009) { try { tizen.application.getCurrentApplication().exit(); } catch (err) {} }
  });
})();
