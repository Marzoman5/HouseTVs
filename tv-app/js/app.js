/* HouseTV Dog Frame — full-screen photo slideshow for Samsung Tizen TVs.
   Pure client-side; no network or storage privileges needed. Photos come from
   window.PHOTOS (see photos/manifest.js), served from the app's own package. */
(function () {
  'use strict';

  var PHOTOS = (window.PHOTOS || []).slice();
  var HOLD_MS = 8000;          // time each photo stays before crossfading
  var DOG_NAME = window.DOG_NAME || '';

  var layers = [document.getElementById('layerA'), document.getElementById('layerB')];
  var pics = [layers[0].querySelector('.pic'), layers[1].querySelector('.pic')];
  var blurs = [layers[0].querySelector('.blur'), layers[1].querySelector('.blur')];
  var caption = document.getElementById('caption');
  var pausedBadge = document.getElementById('paused');

  // ---- Clock (always runs, even with no photos) ----------------------------
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function tickClock() {
    var now = new Date();
    var h = now.getHours(), m = now.getMinutes();
    var ampm = h >= 12 ? 'PM' : 'AM';
    var h12 = h % 12; if (h12 === 0) h12 = 12;
    document.getElementById('clock').textContent = h12 + ':' + pad(m) + ' ' + ampm;
    var days = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
    var mons = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    document.getElementById('date').textContent = days[now.getDay()] + ', ' + mons[now.getMonth()] + ' ' + now.getDate();
  }
  tickClock();
  setInterval(tickClock, 1000 * 15);

  // ---- No photos yet: show the hint and stop (clock keeps going) -----------
  if (!PHOTOS.length) {
    document.getElementById('empty').classList.remove('hidden');
    registerKeys(); // still let BACK exit
    return;
  }

  // ---- Slideshow -----------------------------------------------------------
  var order = shuffle(PHOTOS.map(function (p, i) { return i; }));
  var pos = 0;        // index into `order`
  var active = 0;     // which layer is currently showing
  var paused = false;
  var timer = null;

  function urlFor(name) {
    return 'url("photos/' + encodeURIComponent(name).replace(/%2F/g, '/') + '")';
  }
  function labelFor(name) {
    if (DOG_NAME) return DOG_NAME;
    return name.replace(/\.[a-z0-9]+$/i, '').replace(/[_-]+/g, ' ');
  }
  function preload(name) { var im = new Image(); im.src = 'photos/' + name; }

  function show(idx) {
    var name = PHOTOS[order[idx]];
    var next = 1 - active;
    var layer = layers[next];
    // restart Ken Burns cleanly
    layer.classList.remove('show');
    pics[next].style.animation = 'none';
    void pics[next].offsetWidth;
    pics[next].style.animation = '';
    var u = urlFor(name);
    pics[next].style.backgroundImage = u;
    blurs[next].style.backgroundImage = u;

    // caption
    caption.classList.remove('show');
    setTimeout(function () {
      caption.textContent = labelFor(name);
      caption.classList.add('show');
    }, 400);

    requestAnimationFrame(function () {
      layer.classList.add('show');
      layers[active].classList.remove('show');
      active = next;
    });

    // preload the one after this
    var look = PHOTOS[order[(idx + 1) % order.length]];
    preload(look);
  }

  function advance(step) {
    pos = (pos + (step || 1) + order.length) % order.length;
    if (pos === 0) order = shuffle(order); // reshuffle each full loop
    show(pos);
  }
  function schedule() {
    clearTimeout(timer);
    if (!paused) timer = setTimeout(function () { advance(1); }, HOLD_MS);
  }
  function go(step) { advance(step); schedule(); }

  function togglePause() {
    paused = !paused;
    pausedBadge.classList.toggle('hidden', !paused);
    schedule();
  }

  function shuffle(a) {
    a = a.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1));
      var t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  }

  // first slide
  show(pos);
  schedule();
  registerKeys();

  // ---- TV remote / keyboard ------------------------------------------------
  function registerKeys() {
    try {
      if (window.tizen && tizen.tvinputdevice) {
        ['MediaPlayPause', 'MediaPlay', 'MediaPause', 'ArrowLeft', 'ArrowRight'].forEach(function (k) {
          try { tizen.tvinputdevice.registerKey(k); } catch (e) {}
        });
      }
    } catch (e) {}

    document.addEventListener('keydown', function (ev) {
      switch (ev.keyCode) {
        case 37: go(-1); break;                 // Left  -> previous
        case 39: go(1); break;                  // Right -> next
        case 13: togglePause(); break;          // Enter/OK -> pause
        case 415: case 19: case 10252:          // Play / Pause / PlayPause
          togglePause(); break;
        case 10009:                             // Samsung RETURN/BACK
        case 27:                                // Esc (desktop preview)
          exitApp(); break;
        default: break;
      }
    });
  }

  function exitApp() {
    try {
      if (window.tizen && tizen.application) {
        tizen.application.getCurrentApplication().exit();
        return;
      }
    } catch (e) {}
    window.close();
  }
})();
