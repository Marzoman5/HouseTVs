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
lose their turn (no stacking) · draw one card on your turn and you may play it if it fits.

**FAMO! button** (big round button on each phone):
- Down to one card? Press it before anyone else. It turns **green** when pressing counts.
  With 2 cards on your turn you can call it early.
- Someone else on one card who hasn't called it? Your button turns green and reads **CATCH!**:
  press it and they draw 1.
- Pressing when nobody can be caught costs you 1 card, except in the 10 s after someone reaches
  one card (so everyone mashing it at once is safe). One press per phone every 3 s.

**Host menu** (⚙ on the host's phone; in the lobby the ⚙ MUSIC & TABLE button):
seat order ▲▼, rename ✎ or remove ✕ anyone · ADD A PLAYER (QR back on the TV, joins mid-round with 7 cards) ·
NEW ROUND (reshuffle) · BACK TO QR CODE / LOBBY · TV music on/off · music style (Party, Chill, Disco, Arcade, Jazz)
and table (Classic, Royal, Casino, Midnight, Beach), each fixed or **Random** (a new one every round).

Phones: tap your own chip ("You ✎") to rename yourself. Lost your seat (new browser, cleared data)?
Scan again and type the same name to get your seat and cards back. A phone that leaves the game
(app switched, screen locked, Wi-Fi drop) has its turn skipped after 3 s (it draws a card).

Testing without the family: `node game/dev.js 3001` runs the game alone on port 3001
(`http://127.0.0.1:3001/play`, `/table`); the live game on 3000 is untouched.

## What lives where
- `game/engine.js` — rules (server-authoritative; hands never go to the TV).
- `game/index.js` — WebSocket hub, QR code, routes `/play`, `/table`, `/game/*`. Mounted by `server.js`.
- `game/public/` — `table.*` (TV, **ES5 + external CSS only**), `play.*` (phones), `cards.*` (shared card art + font),
  `sfx.js` (synthesized sound effects and the five music styles, no audio files), `fonts/` (Lilita One, SIL OFL 1.1).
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
- Sound and music were heard on the TV by the family on 2026-12-27 (music stuttered before the fix below).
- The TV's GPU is weak: blur filters, animated `box-shadow` and margin-based shakes made it lag and the music
  stutter. Animate only `transform` and `opacity`; draw glows as static gradients.
- WebAudio on the TV: schedule music ~1 s ahead and resync after a stall instead of firing late notes.
- The TV has no Arial Black / Arial Rounded; anything not in the page's own font falls back to the Samsung system font.
- Restarting `node server.js` clears the game (players must rescan). Changes to `game/public/*` only need a TV reload.
