/* Famo! sound: synthesized with WebAudio, no files. ES5 (runs on the TV too).
   SFX.play(name), SFX.music(on), SFX.unlock() (call from a tap on phones). */
(function (root) {
  'use strict';
  var ctx = null, master = null, musicBus = null, noiseBuf = null;

  function init() {
    if (ctx) return ctx;
    try { ctx = new (root.AudioContext || root.webkitAudioContext)(); } catch (e) { return null; }
    var comp = ctx.createDynamicsCompressor();
    comp.threshold.value = -14; comp.ratio.value = 4;
    comp.connect(ctx.destination);
    master = ctx.createGain(); master.gain.value = 0.9; master.connect(comp);
    musicBus = ctx.createGain(); musicBus.gain.value = 0; musicBus.connect(comp);
    noiseBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
    var d = noiseBuf.getChannelData(0);
    for (var i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    return ctx;
  }
  function now() { return ctx.currentTime; }

  function env(g, t, a, peak, dur) {
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(peak, t + a);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
  }
  function osc(type, f, t, dur, peak, f2, out) {
    var o = ctx.createOscillator(), g = ctx.createGain();
    o.type = type;
    o.frequency.setValueAtTime(f, t);
    if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + dur);
    env(g, t, 0.01, peak, dur);
    o.connect(g); g.connect(out || master);
    o.start(t); o.stop(t + dur + 0.05);
  }
  function noise(t, dur, peak, f1, f2, q, out) {
    var s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
    s.buffer = noiseBuf;
    f.type = 'bandpass'; f.Q.value = q || 1;
    f.frequency.setValueAtTime(f1, t);
    if (f2) f.frequency.exponentialRampToValueAtTime(f2, t + dur);
    env(g, t, 0.005, peak, dur);
    s.connect(f); f.connect(g); g.connect(out || master);
    s.start(t); s.stop(t + dur + 0.05);
  }
  function bell(f, t, peak) {
    osc('sine', f, t, 0.6, peak || 0.18);
    osc('sine', f * 2.01, t, 0.3, (peak || 0.18) * 0.35);
  }

  var S = {
    tap: function (t) { osc('triangle', 900, t, 0.05, 0.08, 1400); },
    card: function (t) { noise(t, 0.16, 0.35, 900, 3800, 0.8); osc('sine', 150, t + 0.1, 0.16, 0.35, 55); },
    deal: function (t) { for (var i = 0; i < 6; i++) noise(t + i * 0.07, 0.08, 0.2, 1500, 4000, 1.2); },
    draw: function (t) { noise(t, 0.12, 0.22, 3000, 1200, 1); },
    turn: function (t) { bell(988, t, 0.14); bell(1319, t + 0.12, 0.12); },
    myturn: function (t) { bell(784, t, 0.2); bell(988, t + 0.1, 0.2); bell(1319, t + 0.2, 0.22); },
    join: function (t) { osc('sine', 300, t, 0.12, 0.3, 900); bell(1175, t + 0.08, 0.15); },
    skip: function (t) { osc('square', 600, t, 0.12, 0.1, 300); osc('square', 600, t + 0.15, 0.2, 0.1, 200); noise(t, 0.3, 0.15, 500, 200, 2); },
    reverse: function (t) { osc('sawtooth', 200, t, 0.35, 0.09, 900); osc('sawtooth', 900, t + 0.35, 0.35, 0.09, 200); },
    big: function (t) {
      osc('sine', 110, t, 0.7, 0.6, 38); noise(t, 0.5, 0.4, 400, 80, 0.7);
      var ch = [196, 247, 294, 392];
      for (var i = 0; i < ch.length; i++) osc('sawtooth', ch[i], t + 0.05, 0.6, 0.06);
    },
    wild: function (t) { var n = [523, 659, 784, 1047, 1319, 1568]; for (var i = 0; i < n.length; i++) bell(n[i], t + i * 0.06, 0.12); },
    famo: function (t) {
      // "FA-MO!" two-note shout + sparkle
      osc('square', 523, t, 0.16, 0.12); osc('square', 659, t, 0.16, 0.08);
      osc('square', 784, t + 0.18, 0.35, 0.12); osc('square', 988, t + 0.18, 0.35, 0.08);
      noise(t + 0.18, 0.4, 0.12, 6000, 9000, 2);
    },
    catch: function (t) { osc('sawtooth', 340, t, 0.5, 0.16, 110); osc('square', 170, t, 0.5, 0.08, 60); bell(1568, t + 0.5, 0.15); },
    oops: function (t) { osc('triangle', 392, t, 0.22, 0.2, 370); osc('triangle', 349, t + 0.25, 0.22, 0.2, 330); osc('triangle', 294, t + 0.5, 0.6, 0.22, 230); },
    one: function (t) { osc('square', 988, t, 0.1, 0.07); osc('square', 988, t + 0.15, 0.1, 0.07); },
    win: function (t) {
      var n = [523, 659, 784, 1047, 784, 1047, 1319];
      var d = [0, 0.13, 0.26, 0.39, 0.6, 0.73, 0.86];
      for (var i = 0; i < n.length; i++) { osc('square', n[i], t + d[i], 0.3, 0.08); bell(n[i], t + d[i], 0.1); }
      for (var k = 0; k < 10; k++) noise(t + 1 + k * 0.09, 0.1, 0.1, 5000 + Math.random() * 4000, 0, 3);
    },
    error: function (t) { osc('square', 180, t, 0.18, 0.08); }
  };

  function play(name) {
    if (!init() || !S[name]) return;
    if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    try { S[name](now() + 0.01); } catch (e) {}
  }

  // ---- background music: five styles, scheduled ahead --------------------------
  // Each style plays one beat (a quarter note) at a time: few nodes per beat so the TV keeps up.
  function hz(m) { return 440 * Math.pow(2, (m - 69) / 12); }
  function kick(t, peak) { osc('sine', 130, t, 0.14, peak || 0.6, 45, musicBus); }
  function hat(t, peak, len) { noise(t, len || 0.04, peak || 0.16, 8000, 0, 4, musicBus); }
  function snare(t, peak) { noise(t, 0.12, peak || 0.25, 1800, 900, 0.8, musicBus); }
  var TRACKS = {
    party: { bpm: 116, chords: [[60, 64, 67], [57, 60, 64], [53, 57, 60], [55, 59, 62]],
      mel: [79, 76, 79, 81, 79, 76, 74, 76, 72, 74, 76, 79, 77, 76, 74, 71],
      beat: function (t, b, bar, step, SPB, ch) {
        osc('triangle', hz(ch[0] - 24), t, SPB * 0.9, 0.5, 0, musicBus);
        if (step % 2 === 0) kick(t); else hat(t);
        osc('square', hz(ch[step % 3] + 12), t, SPB * 0.4, 0.07, 0, musicBus);
        if (b % 2 === 0) osc('triangle', hz(this.mel[(b / 2) % 16]), t, SPB * 1.6, 0.13, 0, musicBus);
      } },
    chill: { bpm: 80, chords: [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 60, 64, 67]],
      mel: [74, 0, 72, 69, 0, 67, 69, 0, 72, 74, 0, 76, 74, 0, 72, 0],
      beat: function (t, b, bar, step, SPB, ch) {
        if (step === 0) { for (var i = 1; i < 4; i++) osc('sine', hz(ch[i]), t, SPB * 3.8, 0.06, 0, musicBus); }
        osc('sine', hz(ch[0] - 24), t, SPB * 0.95, 0.4, 0, musicBus);
        if (step === 0 || step === 2) kick(t, 0.4); else snare(t, 0.12);
        hat(t + SPB * 0.5, 0.06);
        var n = this.mel[b % 16]; if (n) osc('sine', hz(n), t, SPB * 0.9, 0.09, 0, musicBus);
      } },
    disco: { bpm: 122, chords: [[57, 60, 64], [62, 65, 69], [55, 59, 62], [60, 64, 67]],
      beat: function (t, b, bar, step, SPB, ch) {
        kick(t, 0.55);
        hat(t + SPB / 2, 0.22, 0.12);
        osc('sawtooth', hz(ch[0] - 24), t, SPB * 0.4, 0.22, 0, musicBus);
        osc('sawtooth', hz(ch[0] - 12), t + SPB / 2, SPB * 0.35, 0.18, 0, musicBus);
        if (step === 1 || step === 3) { snare(t, 0.2); osc('square', hz(ch[1] + 12), t + SPB / 2, 0.12, 0.06, 0, musicBus); osc('square', hz(ch[2] + 12), t + SPB / 2, 0.12, 0.05, 0, musicBus); }
      } },
    arcade: { bpm: 140, chords: [[60, 64, 67], [55, 59, 62], [57, 60, 64], [53, 57, 60]],
      mel: [72, 76, 79, 84, 83, 79, 76, 74, 72, 74, 76, 77, 79, 77, 76, 74],
      beat: function (t, b, bar, step, SPB, ch) {
        osc('square', hz(ch[0] - 12), t, SPB * 0.45, 0.12, 0, musicBus);
        osc('square', hz(ch[(step + 1) % 3] + 12), t + SPB / 2, SPB * 0.3, 0.05, 0, musicBus);
        if (step % 2 === 0) kick(t, 0.4); else noise(t, 0.06, 0.18, 3000, 0, 1, musicBus);
        osc('square', hz(this.mel[b % 16]), t, SPB * 0.8, 0.06, 0, musicBus);
      } },
    jazz: { bpm: 104, chords: [[62, 65, 69, 72], [55, 59, 62, 65], [60, 64, 67, 71], [57, 61, 64, 67]],
      walk: [0, 3, 5, 7],
      beat: function (t, b, bar, step, SPB, ch) {
        osc('triangle', hz(ch[0] - 24 + this.walk[step]), t, SPB * 0.85, 0.45, 0, musicBus);
        hat(t, 0.1, 0.18); hat(t + SPB * 0.66, 0.06, 0.08); // swung ride
        if (step === 1 || step === 3) { osc('sine', hz(ch[1]), t, SPB * 0.5, 0.07, 0, musicBus); osc('sine', hz(ch[3]), t, SPB * 0.5, 0.06, 0, musicBus); }
      } }
  };
  var musicOn = false, track = 'party', nextBeat = 0, beat = 0, timer = null;
  function scheduleBeat(t, b) {
    var tr = TRACKS[track] || TRACKS.party, SPB = 60 / tr.bpm;
    var bar = Math.floor(b / 4) % 4, step = b % 4;
    tr.beat(t, b, bar, step, SPB, tr.chords[bar]);
    return SPB;
  }
  function tick() {
    var t = now();
    if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    if (nextBeat < t) nextBeat = t + 0.05; // the TV stalled: pick up cleanly, don't fire a burst of late notes
    while (nextBeat < t + 1.2) { nextBeat += scheduleBeat(nextBeat, beat); beat++; }
  }
  function music(on, name) {
    if (!init()) return;
    if (name && TRACKS[name] && name !== track) {
      track = name;
      if (musicOn) { beat = 0; nextBeat = Math.max(nextBeat, now() + 0.1); }
    }
    if (on === musicOn) return;
    musicOn = on;
    var t = now();
    musicBus.gain.cancelScheduledValues(t);
    musicBus.gain.setValueAtTime(musicBus.gain.value, t);
    musicBus.gain.linearRampToValueAtTime(on ? 0.22 : 0, t + 1.2);
    if (on && !timer) { nextBeat = now() + 0.1; timer = setInterval(tick, 300); }
    if (!on && timer) { var tm = timer; setTimeout(function () { if (!musicOn) clearInterval(tm); }, 1400); timer = null; }
  }

  function unlock() {
    if (!init()) return;
    if (ctx.state === 'suspended') { try { ctx.resume(); } catch (e) {} }
    // iOS needs a sound started inside the tap
    var s = ctx.createBufferSource(); s.buffer = ctx.createBuffer(1, 1, 22050); s.connect(ctx.destination); s.start(0);
  }

  root.SFX = { play: play, music: music, unlock: unlock };
})(window);
