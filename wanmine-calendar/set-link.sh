#!/bin/bash
# Usage: set-link.sh <file holding the private calendar link>  |  set-link.sh --remove     Never prints the link.
cd "$(dirname "$0")"; . ./env.sh
D=/data/data/$APP_ID/files
if [ "$1" = --remove ]; then a shell "rm -f $D/calendar-link.txt"; else
  [ -s "$1" ] || { echo "No link file: $1"; exit 1; }
  mkdir -p build; tr -d ' \r\n' < "$1" > build/link.tmp; a push build/link.tmp /data/local/tmp/link.tmp >/dev/null; rm -f build/link.tmp
  a shell "u=\$(stat -c %u /data/data/$APP_ID); mkdir -p $D; cat /data/local/tmp/link.tmp > $D/calendar-link.txt; rm /data/local/tmp/link.tmp; chown \$u:\$u $D $D/calendar-link.txt; chmod 700 $D; chmod 600 $D/calendar-link.txt; restorecon -R $D"
fi
a shell "am broadcast -n $APP_ID/.Command" | tail -1
