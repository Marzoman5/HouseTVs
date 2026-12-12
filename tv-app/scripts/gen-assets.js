/* Generates PNGs with zero dependencies (Node's built-in zlib):
   - icon.png        : app icon (paw print)
   - photos/sample-*.png : two placeholder slides so the frame runs before real photos
   Run: node scripts/gen-assets.js   (from the tv-app folder) */
'use strict';
const zlib = require('zlib');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');

function png(width, height, draw) {
  const buf = Buffer.alloc(width * height * 4);
  const px = (x, y, r, g, b, a) => {
    if (x < 0 || y < 0 || x >= width || y >= height) return;
    const i = (y * width + x) * 4;
    const na = a / 255, ia = 1 - na;
    buf[i]   = Math.round(r * na + buf[i]   * ia);
    buf[i+1] = Math.round(g * na + buf[i+1] * ia);
    buf[i+2] = Math.round(b * na + buf[i+2] * ia);
    buf[i+3] = Math.min(255, buf[i+3] + a);
  };
  draw(px, width, height);

  // raw image: filter byte 0 per scanline
  const raw = Buffer.alloc((width * 4 + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (width * 4 + 1)] = 0;
    buf.copy(raw, y * (width * 4 + 1) + 1, y * width * 4, (y + 1) * width * 4);
  }
  const idat = zlib.deflateSync(raw, { level: 9 });

  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length, 0);
    const t = Buffer.from(type, 'ascii');
    const body = Buffer.concat([t, data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(crc32(body) >>> 0, 0);
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
  return Buffer.concat([
    Buffer.from([137,80,78,71,13,10,26,10]),
    chunk('IHDR', ihdr), chunk('IDAT', idat), chunk('IEND', Buffer.alloc(0)),
  ]);
}

const CRC = (() => {
  const t = new Int32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    t[n] = c;
  }
  return t;
})();
function crc32(buf) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < buf.length; i++) c = CRC[(c ^ buf[i]) & 0xFF] ^ (c >>> 8);
  return c ^ 0xFFFFFFFF;
}

function disc(px, cx, cy, r, color) {
  for (let y = Math.floor(cy - r); y <= cy + r; y++)
    for (let x = Math.floor(cx - r); x <= cx + r; x++) {
      const dx = x - cx, dy = y - cy, d = Math.sqrt(dx*dx + dy*dy);
      if (d <= r) { const a = d > r - 1.5 ? Math.round(255 * (r - d) / 1.5) : 255; px(x, y, color[0], color[1], color[2], Math.max(0, Math.min(255, a))); }
    }
}
function ellipse(px, cx, cy, rx, ry, color) {
  for (let y = Math.floor(cy - ry); y <= cy + ry; y++)
    for (let x = Math.floor(cx - rx); x <= cx + rx; x++) {
      const dx = (x - cx) / rx, dy = (y - cy) / ry, d = Math.sqrt(dx*dx + dy*dy);
      if (d <= 1) { const a = d > 0.94 ? Math.round(255 * (1 - d) / 0.06) : 255; px(x, y, color[0], color[1], color[2], Math.max(0, Math.min(255, a))); }
    }
}

// ---- icon: rounded dark tile + warm paw print ----
const S = 256, rad = 52, bg = [17, 20, 27], paw = [243, 233, 216];
const icon = png(S, S, (px) => {
  for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
    let inside = true;
    const corners = [[rad,rad],[S-rad,rad],[rad,S-rad],[S-rad,S-rad]];
    if (x < rad && y < rad) inside = Math.hypot(x-rad, y-rad) <= rad;
    else if (x > S-rad && y < rad) inside = Math.hypot(x-(S-rad), y-rad) <= rad;
    else if (x < rad && y > S-rad) inside = Math.hypot(x-rad, y-(S-rad)) <= rad;
    else if (x > S-rad && y > S-rad) inside = Math.hypot(x-(S-rad), y-(S-rad)) <= rad;
    if (inside) px(x, y, bg[0], bg[1], bg[2], 255);
  }
  ellipse(px, 128, 158, 46, 38, paw);      // main pad
  disc(px, 86, 96, 20, paw);               // toes
  disc(px, 128, 80, 22, paw);
  disc(px, 170, 96, 20, paw);
  disc(px, 196, 138, 17, paw);
  disc(px, 60, 138, 17, paw);
});
fs.writeFileSync(path.join(ROOT, 'icon.png'), icon);
console.log('wrote icon.png');

// ---- two sample slides (soft gradients) so the frame isn't empty ----
function gradient(name, c1, c2) {
  const W = 1280, H = 720;
  const out = png(W, H, (px) => {
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const t = (x / W + y / H) / 2;
      const r = Math.round(c1[0] + (c2[0]-c1[0]) * t);
      const g = Math.round(c1[1] + (c2[1]-c1[1]) * t);
      const b = Math.round(c1[2] + (c2[2]-c1[2]) * t);
      px(x, y, r, g, b, 255);
    }
    disc(px, W*0.5, H*0.42, 150, [255,255,255]); // soft highlight
  });
  const dir = path.join(ROOT, 'photos');
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, name), out);
  console.log('wrote photos/' + name);
}
gradient('sample-sunrise.png', [28, 32, 54], [196, 132, 96]);
gradient('sample-dusk.png',    [18, 24, 40], [92, 74, 140]);
