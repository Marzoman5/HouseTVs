# Today: a very simple day screen for a Wanmine digital calendar

Turns a 10.1" Wanmine wall calendar (an Android 6 tablet) into one calm screen: the day, the part of
the day, the time, the date and the next event from a Google Calendar. Made for someone with memory
loss who can't use the stock app. Nothing to touch, nothing to pay, no server.

This file is also the handover for the next person or agent. Each statement says whether it was
tested. Everything here comes from **one device**, set up on 30 December 2026.

## Contents

1. [What it does](#what-it-does)
2. [The device](#the-device)
3. [Get USB control](#get-usb-control)
4. [Back up first](#back-up-first)
5. [Build and install](#build-and-install)
6. [Connect the Google Calendar](#connect-the-google-calendar)
7. [Everyday use](#everyday-use)
8. [Debugging](#debugging)
9. [Problems found and fixes](#problems-found-and-fixes)
10. [How the code works](#how-the-code-works)
11. [What was tested, and what was not](#what-was-tested-and-what-was-not)
12. [Undo](#undo)
13. [Next steps](#next-steps)

## What it does

- **Day screen:** weekday, Morning / Afternoon / Evening, time, date, and one green box with the next
  event in plain words, such as "Lunch / Tomorrow at 12:30 in the afternoon" or "Lunch / Now".
- **Looks at most 6 days ahead,** so a weekday name always means the coming one. With nothing coming
  up, the box disappears and the day and time get bigger.
- **Night screen:** dim, 9 PM to 7 AM. It waits for timed events still on or still to come that
  evening, but never past midnight. All-day events don't delay it.
- **Refreshes every 2 minutes.** After a failure it retries after 1 minute, and also when Wi-Fi returns.
- **Works without Wi-Fi** from the last good copy of the calendar.
- **Comes back by itself** if another app, a settings page or the power button covers it.
- **"One moment"** shows instead of a date when the clock is clearly wrong (year before 2026).
- **Read only.** It never changes the calendar. Add events in Google Calendar or by voice assistant.

## The device

| | |
|---|---|
| Model | `QT101F02`, Spreadtrum sc8830, about 1 GB RAM |
| Android | 6.0 (SDK 23), security patch 2016-05-01, WebView 107 |
| Build | `7731_QT101F02_WANMINE_EN_202609031813` |
| Screen | 1280 x 800, density override 190 |
| Stock app | `com.hxzl.wanminedev` 1.2.23. It is the **device owner** and also a home app |
| Root | `adb shell` is already root |
| Battery | Yes, so unplugging the power does not always restart it |

Because the security patches stop in 2016, don't sign in to accounts on it or use it for browsing.
The vendor's updater `com.adups.fota` is present and was left alone.

USB IDs, which tell you what state it is in:

| Windows shows | Meaning |
|---|---|
| `VID_1782&PID_4002` | MTP + ADB. This is what you need |
| `VID_1782&PID_4001` | MTP only: USB debugging is off |
| Nothing with `VID_1782` | Charging only, a bad cable, or debugging and MTP both off |

```powershell
Get-PnpDevice -PresentOnly | ? InstanceId -match 'VID_1782' | select InstanceId
```

## Get USB control

Use a USB **data** cable into a USB-A port. Reports from other owners say USB-C to USB-C doesn't connect.

**First time, from the stock app:**

1. Open Wanmine **Settings > About**.
2. Tap **Wanmine version** 5 times, then **Peer ID** 5 times. A hidden menu opens.
3. Turn on **ADB**, then press **App** to reach Android Settings.
4. In **Developer options**, set **Select USB configuration** to **MTP** and turn on **USB debugging**.
   If Developer options is missing, tap the build number 7 times in **About tablet**.
5. Accept **Allow USB debugging?** on the calendar and tick **Always allow**.

**Once this app is installed:** tap the top-left corner 5 times, then the bottom-right corner 5 times,
within 15 seconds. Choose **Connect to laptop**. The corner taps only work on *our* screen, not in Wanmine.

Then set it to stay in the right USB mode:

```bash
adb -s SERIAL shell setprop persist.sys.usb.config mtp,adb
adb -s SERIAL shell settings put global stay_on_while_plugged_in 3
```

Shipped values were `charging,adb` and `0`.

> **Wanmine appears to switch USB debugging off whenever it starts**, and debugging was also off after a
> restart. Losing ADB after opening Wanmine is expected. Use **Connect to laptop** to get it back.

## Back up first

Do this before changing anything. It took about 1.4 GB. **The backup contains Wi-Fi passwords and
account data: never commit or share it.** Restoring from it has not been tested.

```bash
export MSYS_NO_PATHCONV=1; B=calendar-backup; mkdir -p $B
a(){ adb -s SERIAL "$@" </dev/null; }
a shell 'stop daemonsu; sync'            # daemonsu keeps rewriting /system, which breaks the checksums
for p in mmcblk0boot0 mmcblk0boot1 $(seq -f 'mmcblk0p%g' 1 22); do
  a exec-out "dd if=/dev/block/$p bs=1048576 2>/dev/null" > $B/$p.img
  echo "$p $(a shell md5sum /dev/block/$p | cut -d' ' -f1) $(md5sum $B/$p.img | cut -d' ' -f1)"   # must match
done
a exec-out 'cd / && busybox tar -cf - data 2>/dev/null' > $B/data.tar   # busybox tar, not the built-in tar
a shell 'start daemonsu'
a shell getprop > $B/getprop.txt
for n in system secure global; do a shell "settings list $n" > $B/settings-$n.txt; done
```

Compare the file count in `data.tar` with `busybox find data ! -type s` on the device.

## Build and install

You need Bash (Git Bash on Windows), JDK 17, `adb`, and Android SDK build-tools 35.0.0 with
`platforms/android-35`. No Gradle, no downloads during the build. Only Windows with Git Bash was tested.

```bash
cd wanmine-calendar
cp local.env.example local.env     # fill in SERIAL and the paths
bash build.sh                      # runs the tests, then writes build/today.apk
```

`APP_ID` matters when updating an existing calendar. Check what is installed and use the same id:

```bash
adb -s SERIAL shell pm list packages | grep today
```

A different id installs a *second* app. A different signing key makes the install fail. Keep the
`debug.keystore` used for the first install; losing it means uninstalling, which also removes the link.

**Quick update of an app that is already set up:**

```bash
adb -s SERIAL install -r build/today.apk
adb -s SERIAL shell input keyevent 3        # Home: brings our screen back
```

**First install:** save the calendar link as `calendar-link.txt` (next section), then:

```bash
bash setup.sh
```

It waits up to 55 minutes for USB, then installs, grants the permission behind **Connect to laptop**,
loads the link, and repeats until everything checks out. It ends with `ALL DONE` and a screenshot in
`build/live.png`. It needs our app to be the home app:

```bash
adb -s SERIAL shell am start -a android.settings.HOME_SETTINGS    # choose "Today" on the calendar
```

Raise `versionCode` and `versionName` in `AndroidManifest.xml` for each change. `setup.sh` compares
`versionName` to decide whether to install.

## Connect the Google Calendar

1. On a computer: Google Calendar > **Settings** > the calendar > **Integrate calendar** >
   **Secret address in iCal format**. Not the public address.
2. Save it as the only line in `calendar-link.txt` in this folder. It is gitignored.
3. Run `bash set-link.sh calendar-link.txt`. It never prints the link.
4. Delete `calendar-link.txt`. The device keeps its own copy.

**Anyone with that link can read the calendar.** Don't paste it into chats, logs or issues. If it
leaks, press **Reset** next to it in Google Calendar and load the new one. `bash set-link.sh --remove`
takes it off the device.

Google decides how fast that link updates. In our one timed test a deleted event was gone in about a
minute. Google doesn't promise that, so don't rely on it for last-minute changes.

## Everyday use

- **Family menu:** 5 taps top-left, then 5 taps bottom-right. It has Wi-Fi settings, All settings,
  Connect to laptop, Open Wanmine, and Back to the day screen. The day screen returns after 10 minutes.
- **New house:** family menu > **Wi-Fi settings**.
- **Power:** use the wall charger. A laptop's USB may stop charging when the laptop sleeps.
- **Something looks wrong:** hold the power button to turn it off, then on. Our screen opens by itself.

## Debugging

Load the helper first. `a` is `adb` limited to this one device:

```bash
cd wanmine-calendar && . ./env.sh; F=/data/data/$APP_ID/files
```

| Question | Command |
|---|---|
| What is in front? | `a shell 'dumpsys window \| grep mCurrentFocus'` |
| What does it look like? | `a exec-out screencap -p > build/shot.png` |
| When did it last refresh? | `a shell "ls -l $F/calendar.ics"` |
| Does Google still send an event? | `a shell "grep -c 'SUMMARY:Lunch' $F/calendar.ics"` |
| Refresh now | `a shell "am broadcast -n $APP_ID/.Command"` |
| App messages | `a shell "logcat -d \| grep 'Today'"` |
| Crashes | `a shell 'logcat -d \| grep -A5 "FATAL EXCEPTION"'` |
| Installed version | `a shell "dumpsys package $APP_ID \| grep versionName"` |

**An event is wrong or won't go away.** Work from the source outwards:

1. Is it still in Google Calendar, on the right calendar? A phone may not have synced the deletion.
2. Refresh, then `grep` for it in `calendar.ics`. If it is there, Google is still sending it.
3. If it is not there but still on screen, the fault is in our app.

**Test the night screen:** turn off automatic time, set the clock, then put both back.

```bash
a shell 'settings put global auto_time 0; date 123022302026.00; am broadcast -a android.intent.action.TIME_SET'
a shell "date $(date +%m%d%H%M%Y.%S); settings put global auto_time 1"
```

**Test without Wi-Fi:** `a shell 'svc wifi disable'`, restart the app, look, then `svc wifi enable`.

## Problems found and fixes

| Problem | Cause | Fix |
|---|---|---|
| Windows doesn't see the calendar | Shipped USB mode is charging only | Set USB configuration to MTP; see [USB control](#get-usb-control) |
| ADB vanishes after opening Wanmine or restarting | Wanmine appears to turn debugging off at start | **Connect to laptop** toggles `adb_enabled` off and on. Needs `WRITE_SECURE_SETTINGS`, granted once by `setup.sh` |
| "Tapping 5 times does nothing" | Our corner taps were tried while Wanmine was in front | Restart so our screen opens, or use Wanmine's own hidden menu |
| Backup of `/data` was only 3.6 MB, with no error | The built-in `tar` stops at sockets and long names | Use `busybox tar`, and compare file counts |
| Partition checksums changed between reads | `daemonsu` keeps rewriting `/system` | Stop it during the backup, then start it again |
| `dpm set-device-owner` fails | Wanmine is already the device owner | Don't use kiosk mode. Be the home app and return automatically |
| App didn't return in front of Wanmine | Both are home apps, so a Home intent isn't enough | `moveTaskToFront` plus the Home intent (`REORDER_TASKS`) |
| Power button left a black screen | Keep-screen-on doesn't wake a sleeping screen | Short wake lock with `ACQUIRE_CAUSES_WAKEUP` |
| Refresh command was ignored | The app's own `DUMP` permission check blocked the broadcast | Manifest receiver guarded by `DUMP`, calling the live screen directly |
| `date -s 20261230.223000` did nothing | Android 6 `date` wants another format | `date MMDDhhmmYYYY.ss`, then send `TIME_SET` |
| Browser couldn't open a page pushed to `/sdcard` | adb runs as root and sees different storage | Use `/data/media/0/Download` |
| Deleted event stayed for minutes | The app refreshed every 10 minutes | Now every 2 minutes |
| "It is night time" appeared as an evening event began | Night started at 9 regardless | Night now waits for timed events, up to midnight |
| Git Bash broke paths like `/data/...` | It rewrites them to Windows paths | `MSYS_NO_PATHCONV=1`, set only for adb calls |
| Loops stopped after the first `adb shell` | adb swallowed the loop's input | `</dev/null` on every call |
| USB dropped halfway through an install | The calendar was being restarted | `setup.sh` checks every step and retries |

If other Android devices share the network, always pass `-s SERIAL`. Never run bare `adb` commands.

## How the code works

Plain Java and the Android SDK, minSdk and targetSdk 23. No layouts: one `View` draws everything.

| File | Job |
|---|---|
| `MainActivity.java` | Full screen, refresh timer, automatic return, family menu, brightness |
| `TodayView.java` | Draws the day, night and "One moment" screens on a 1078 x 674 layout, scaled to fit |
| `Events.java` | Reads iCal text, handles repeats, picks the next event, decides day or night. No Android classes |
| `Feed.java` | Downloads the calendar and keeps the last complete copy. Never logs the link |
| `Command.java` | "Refresh now" over adb |
| `test/EventsTest.java` | Desktop tests with made-up events: repeats, moved and skipped dates, clock changes, night rules |
| `ideas/day-ideas.html` | Clickable drawings of full-day and other-day screens. Not built |

Settings worth knowing: `REFRESH_EVERY` and `RETURN_AFTER` in `MainActivity`; `NIGHT_FROM`, `NIGHT_TO`
and `DAYS_AHEAD` in `Events`.

`build.sh` runs `aapt2`, `javac`, `d8`, `zipalign` and `apksigner` directly. It prints notes about
deprecated APIs, and `d8` logs a missing Jackson class that biweekly only needs for JSON. Both are harmless.

Libraries in `libs/`, identical to Maven Central by checksum: `biweekly` 0.6.8 and `vinnie` 2.0.2. Their
licences are inside the jars.

**Design rules:** the resting screen is always today; big text and few words; no small targets; nothing
that needs a swipe; plain phrases like "in the afternoon"; show nothing rather than something wrong.

## What was tested, and what was not

**Tested on the calendar**

- Day screen with a real Google Calendar, automatic refresh, and night screen at a real 9 PM with no event
- Wi-Fi off plus an app restart: still showed the right event
- Swipes and Back do nothing; it returns over Settings, over Wanmine, and after the power button
- Opens by itself after a restart
- **Connect to laptop** pressed with USB attached: ADB dropped and returned within seconds

**Tested only on a computer:** the night screen waiting for a late event, clock changes, and the repeat rules.

**Not tested**

- A real power cut with an empty battery
- **Connect to laptop** straight after a restart or after opening Wanmine
- Restoring the backup
- Adding events by voice assistant, and how long those take to appear
- Running for days without a restart
- The first-install path of `setup.sh` in this folder on a new device. The app it builds has the same
  code as the one installed, but these tidied scripts have not been run against the calendar yet

## Undo

Wanmine was never modified, so going back is quick:

```bash
adb -s SERIAL uninstall "$APP_ID"     # Wanmine becomes the home screen again
adb -s SERIAL shell settings put global stay_on_while_plugged_in 0
adb -s SERIAL shell setprop persist.sys.usb.config charging,adb
```

## Next steps

- Choose a full-day design from `ideas/day-ideas.html`. The suggestion is today's list plus one big
  "See tomorrow" button, with other days in blue and an automatic return to today.
- Link a voice assistant to the same calendar and time how long a new event takes.
- Run the untested checks above.

## Sources

The hidden-menu steps come from other owners' notes in
[wesbos/photo-frame-dashboard issue 364](https://github.com/wesbos/photo-frame-dashboard/issues/364).
