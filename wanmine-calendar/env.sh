# Sourced by the other scripts. Defines a() = adb for this one device only, so other Android devices are never touched.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ -f "$ROOT/local.env" ] || { echo "Copy local.env.example to local.env and fill it in first."; exit 1; }
. "$ROOT/local.env"
m(){ if command -v cygpath >/dev/null; then cygpath -m "$1"; else echo "$1"; fi; }
# MSYS_NO_PATHCONV stops Git Bash rewriting /data/... ; stdin is closed because adb shell would swallow a loop's input.
a(){ [ -n "$SERIAL" ] || { echo "Set SERIAL in local.env" >&2; return 1; }; MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@" </dev/null; }
