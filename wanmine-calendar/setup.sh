#!/bin/bash
# Waits for the calendar on USB, then installs the app, gives it the link in calendar-link.txt and captures the screen. Retries if USB drops.
cd "$(dirname "$0")"; . ./env.sh; e=$(( $(date +%s)+3300 ))
up(){ [ "$(a get-state 2>/dev/null | tr -d '\r')" = device ]; }
P=$APP_ID; V=versionName=$(grep -o 'versionName="[^"]*' AndroidManifest.xml | cut -d\" -f2); W=$(wc -c < <(tr -d ' \r\n' < ./calendar-link.txt))
while [ $(date +%s) -lt $e ]; do
  up || { sleep 2; continue; }
  sleep 3; up || continue
  echo "$(date +%T) connected"
  v=$(a shell "dumpsys package $P | grep -m1 versionName" | tr -d '\r '); [ "$v" = $V ] || a install -r build/today.apk 2>&1 | tail -1
  a shell "pm grant $P android.permission.WRITE_SECURE_SETTINGS"
  bash ./set-link.sh ./calendar-link.txt >/dev/null 2>&1
  a shell 'input keyevent 3'; sleep 3; a shell "am broadcast -n $P/.Command" | tail -1; sleep 14
  v=$(a shell "dumpsys package $P | grep -m1 versionName" | tr -d '\r ')
  g=$(a shell "dumpsys package $P | grep -c 'WRITE_SECURE_SETTINGS: granted=true'" | tr -d '\r ')
  n=$(a shell "wc -c < /data/data/$P/files/calendar-link.txt" | tr -d '\r '); c=$(a shell "grep -c 'X-WR-CALNAME:$CALENDAR_NAME' /data/data/$P/files/calendar.ics" | tr -d '\r ')
  f=$(a shell 'dumpsys window | grep mCurrentFocus' | grep -c $P)
  echo "$v grant=$g link=$n/$W family=$c ours-in-front=$f"
  if [ "$v" = $V ] && [ "$g" -ge 1 ] && [ "$n" = "$W" ] && [ "$c" = 1 ] && [ "$f" = 1 ]; then a exec-out screencap -p > build/live.png; [ -s build/live.png ] && { echo "$(date +%T) ALL DONE"; exit 0; }; fi
  sleep 3
done; echo "not finished in 55 minutes"
