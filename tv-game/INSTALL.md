# Famo! — family card game on the TV

An original colour-and-number card game for 2–10 players. The **TV shows the table**,
each **phone is that player's hand**. The game runs on the HouseTVs PC (the same
`node server.js`, port 3000), and the TV app just shows it full screen.

```
phones ──Wi-Fi──► HouseTVs PC :3000  (game/ : rules, QR, /play, /table)
                        ▲
TV app "Famo!" ─────────┘  (tv-game/ : loader, shows /table)
```

## Playing
1. Make sure `node server.js` is running on the HouseTVs PC (it serves the remote, Alexa, Hue and Famo!).
2. Open **Famo!** on the TV (Apps row, or `sdb -s 192.168.1.211:26101 shell 0 was_execute HtvFamo001.Famo`).
3. Everyone scans the **QR code** on the TV (or opens `http://192.168.1.180:3000/play`) and types a name.
   The first person in is the **host**: their phone gets the START button.
4. On your turn your phone buzzes and playable cards glow. Tap one to play it; tap DRAW if you can't.
5. When someone empties their hand, the TV shows the winner. The host taps **PLAY AGAIN**.

House rules: match colour, number or symbol · Wilds any time · +2/+4 make the next player draw and
lose their turn (no stacking) · draw one card on your turn and you may play it if it fits ·
"one card left" is announced automatically · a player whose phone drops off is auto-drawn after 25 s.

## What lives where
- `game/engine.js` — rules (server-authoritative; hands never go to the TV).
- `game/index.js` — WebSocket hub, QR code, routes `/play`, `/table`, `/game/*`. Mounted by `server.js`.
- `game/public/` — `table.*` (TV, **ES5 + external CSS only**), `play.*` (phones), `cards.*` (shared card art).
- `tv-game/` — the Tizen app: `index.html` + `js/loader.js` + `css/loader.css`, `config.xml`, `icon.png`.
  The game server address is in `tv-game/js/server.js`.

**Changing the game or its look needs no reinstall**: edit `game/public/*`, then reload the TV
(close and reopen the app). Only edits under `tv-game/` need a rebuild.

## Build + install the TV app
Prereqs are the same as the Dog Frame (`tv-app/INSTALL.md`): Tizen Studio at `C:\tizen-studio`,
TV in Developer Mode with this PC as host, cert profile **CasperTV**.

```powershell
powershell -ExecutionPolicy Bypass -File tv-game\scripts\build-famo.ps1 -TvIp 192.168.1.211 -CertProfile CasperTV
```
The script copies only the app files to a clean `C:\tizentmp-famo`, signs, and installs.
Package is about 160 KB. The icon is rendered from `tv-game/scripts/icon.html` with headless Edge:
```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --hide-scrollbars --window-size=512,512 --screenshot="$PWD\tv-game\icon.png" "file:///$($PWD -replace '\\','/')/tv-game/scripts/icon.html"
```

## Gotchas found while building it (2026-12-27)
- **Inline `<style>` blocks were ignored** in the TV app page: the iframe came up 300x150, unstyled.
  Keep CSS in `.css` files; the loader also sizes the frame in pixels from JS.
- The TV engine is **Tizen 3 WebKit 538.1 (≈ Chromium 47)**: ES5 only on the table page, no CSS
  variables, grid, flex `gap` or `inset`. The phone page can be modern.
- `config.xml` needs the `internet` privilege, `<access origin="*">` and `<tizen:allow-navigation>`
  to load the table from the PC.
- `sdb shell 0 debug <appid>` answered only `closed` until a trailing number was added:
  `sdb -s <tv>:26101 shell 0 debug HtvFamo001.Famo 30` prints a debug port; `sdb forward` it and use
  DevTools `Runtime.evaluate`. The table runs in the iframe's execution context (the 2nd one).
- The CasperTV certificate **expires 2026-12-31**. If Famo! (or the Dog Frame) stops opening in January,
  renew the certificate and rerun the build script.
- The TV volume was muted when tested, so the sound effects (tiny WebAudio synth) were not heard yet.
