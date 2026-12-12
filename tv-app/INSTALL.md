# HouseTV Dog Frame — install onto the TV

A full-screen photo-frame **app that runs on the Samsung TV itself** (Tizen web app).
Sideloaded via Developer Mode — no Samsung store, no account purchase.

> **Two things are required that can't be scripted away:**
> 1. A **Samsung signing certificate** tied to *your* TV (one-time, needs a free Samsung account).
> 2. The **TV and this PC on the same Wi-Fi/LAN** (the build is offline; the *install* is not).

---

## 0. What you need

- The TV on your home network, and this PC on the **same** network.
- A free **Samsung account** (for the distributor certificate).
- ~**6 GB** disk for Tizen Studio.

## 1. Install Tizen Studio (one-time)

1. Download **Tizen Studio (with IDE)** for Windows: <https://developer.tizen.org/development/tizen-studio/download>
2. Install it (default path `C:\tizen-studio`).
3. Open **Package Manager** → install:
   - **Tizen SDK tools**
   - **TV Extensions** (expand "Extension SDK" → Samsung Certificate Extension + TV Extensions)
4. Add the CLIs to your PATH (so `tizen` and `sdb` work in PowerShell):
   - `C:\tizen-studio\tools`
   - `C:\tizen-studio\tools\ide\bin`

   Verify in a new terminal: `tizen version` and `sdb version`.

## 2. Create the signing certificate (one-time)

Samsung TVs only run packages signed with a **distributor certificate bound to the TV's DUID**.

1. Turn on **Developer Mode on the TV** first (needed to read the DUID):
   - Apps → type **12345** on the remote/number pad → set **Developer mode ON**,
     enter **this PC's IP** as the host IP → **OK** → reboot the TV.
   - (No remote? The HouseTVs web controller's number pad + arrows can do this.)
2. In Tizen Studio: **Tools → Certificate Manager → + → Samsung → TV**.
3. Sign in with your Samsung account; create/author an **Author certificate** (pick any password; keep the key-backup it offers).
4. For the **Distributor certificate**, it asks for the TV's **DUID**:
   - Easiest: with the TV reachable, run `sdb connect <TV-IP>` then `sdb devices` — the
     Certificate Manager's "DUID" dropdown will list the connected TV. Select it.
5. Finish. Note the **profile name** you gave it (e.g. `HouseTV`) — you'll pass it to the build.

## 3. Add your photos

```powershell
# copy your dog pics into tv-app\photos\  (then, from tv-app\)
node scripts/make-photo-manifest.js
```
Delete the `sample-*.png` placeholders once you've added real ones. See `photos/README.md`.

## 4. Build + install onto the TV

With the TV on and on the same LAN:

```powershell
# from the tv-app folder
powershell -ExecutionPolicy Bypass -File .\scripts\build-tv-app.ps1 -TvIp 192.168.1.211 -CertProfile HouseTV
```

That script: refreshes the photo list → `tizen build-web` → `tizen package` (signs the `.wgt`)
→ `sdb connect` → `tizen install`. When it finishes, the app appears in the TV's **Apps** row
as **HouseTV Dog Frame**. Launch it there.

### Manual equivalent (if you prefer step-by-step)
```powershell
tizen build-web -- .
tizen package -t wgt -s HouseTV -- .\.buildResult
sdb connect 192.168.1.211
tizen install -n HouseTVDogFrame.wgt -t 192.168.1.211:26101 -- .\.buildResult
```

## On the TV (remote keys)
- **Left / Right** — previous / next photo
- **OK/Enter** or **Play/Pause** — pause / resume the slideshow
- **Return (Back)** — exit the app

## Updating photos later
Add/remove files in `photos/`, then re-run the **build** command in step 4 — it re-packages and
re-installs over the old copy.

## Troubleshooting
- **`tizen`/`sdb` not found** → PATH not set (step 1.4); open a fresh terminal.
- **Install fails with a signature/author error** → the cert profile's distributor DUID doesn't
  match this TV. Redo step 2.4 with the TV connected.
- **`sdb connect` refused** → Developer Mode off, wrong host IP on the TV, or you're not on the
  same subnet. Re-check step 2.1. Port is **26101**.
- **Black screen, no photos** → `photos/manifest.js` is empty; run `make-photo-manifest.js`.

## Notes
- Dev Mode apps can self-expire after a number of days on some firmware; just re-run the build
  to refresh. This is a Samsung limitation of sideloaded apps, not a bug here.
- The app is fully offline and self-contained — photos ship **inside** the package.
