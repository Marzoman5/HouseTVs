# Spyglass: team word game for the TV

An original team word game (same idea as the well-known spy word games: two teams, one clue-giver each,
a 5x5 board of words). Original name, look and 443-word list. Runs next to Famo! on the same house server.

- **TV app:** `Spyglass` (`HtvSpyg001.Spyglass`), installed next to Dog Frame and Famo!. It is only a loader:
  it waits for the PC and shows `http://192.168.1.180:3000/spyglass/table` full screen.
- **Phones:** scan the QR on the TV, or open `http://192.168.1.180:3000/spy`.
- **Game code:** `spyglass/` (engine, server hub, pages), mounted in `server.js` next to `game/`.
  Game changes need no reinstall: restart `node server.js` (that clears the current game), or for page-only
  edits just reopen the app.

## How to play
1. Open Spyglass on the TV. Everyone scans the QR and types a name.
2. On the teams screen **everyone picks their own team** (EMBER / TIDE buttons) and one person per team taps
   **I'll give the clues this round**. The first phone to join is the **host**: it can also move anyone (→),
   pick clue-givers (🔍), rename (✎), remove (✕) or SHUFFLE TEAMS, then taps START.
3. Clue-givers see the key on their phone: coloured edges for each team's words, beige for bystanders,
   the black card is the **trap**. They type a one-word clue and a number.
4. Guessers tap a word to pick it, then press the big **REVEAL** button. Up to number+1 guesses (0 = no limit).
   - Your word: keep going. Bystander: turn over. Other team's word: turn over (it counts for them).
   - The trap: your team loses at once.
   - **WE'RE DONE · END OUR TURN** stops guessing early (shown when no word is picked).
5. First team to find all its words wins. The team going first has 9 words, the other 8; teams alternate first.

**Teams:** any sizes of 2 or more (2v2, 2v3, 3v5…). A team of one can't play (nobody to give clues to).
**Everyone on one team** (good for 2–3 people): you play together against the computer "shadow" team, which turns
over one of its own words after each of your turns. Find yours first.

**After each game** the host taps **NEXT ROUND**: back to the teams screen, where the clue-giver job has already
moved to the next person on each team. Anyone can still switch team or take the clue job before START.
**Host menu (⚙ during a game):** NEXT ROUND (teams & clue-givers), QUICK NEW BOARD (clue-givers rotate, no teams
screen), TV music on/off, team editor.
If the host's phone drops, they keep host for 20 s, then it moves to someone online.
A phone that reloads or switches apps rejoins its seat; typing the same name also takes back an away seat.

## Build and install the TV app
Only needed for edits under `tv-spyglass/` (the loader, icon or server address in `js/server.js`).
```powershell
powershell -ExecutionPolicy Bypass -File tv-spyglass\scripts\build-spyglass.ps1 -TvIp 192.168.1.211 -CertProfile CasperTV
```
Installing does not open the app. To open it: `sdb -s 192.168.1.211:26101 shell 0 was_execute HtvSpyg001.Spyglass`.
After installing, overwrite the leftover package on the TV with a tiny file (Git Bash needs `MSYS_NO_PATHCONV=1`):
`sdb -s 192.168.1.211:26101 push tiny.wgt /home/owner/share/tmp/sdk_tools/tmp/Spyglass.wgt`.

The app quits itself when it leaves the screen (Home, another app), so its music never plays over normal TV.

Icon: rendered from `tv-spyglass/scripts/icon.html` with headless Edge:
```powershell
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --hide-scrollbars --window-size=512,512 --screenshot="$PWD\tv-spyglass\icon.png" "file:///$($PWD -replace '\\','/')/tv-spyglass/scripts/icon.html"
```

## Testing on the PC
`node spyglass/dev.js 3002` runs Spyglass alone on port 3002 (phone page at `/spy`, TV page at `/spyglass/table`).
The TV page rules from Famo! apply: ES5 only, external CSS only, animate transform/opacity only, no CSS variables,
grid or flex gap (Tizen 3 WebKit, about Chromium 47). It shares Famo!'s font (`/game/fonts`) and sounds (`/game/sfx.js`).
