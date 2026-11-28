#!/usr/bin/env bash
# Start TuxPilot against a test profile: fake /sys, private D-Bus with fake services, optionally under Xvfb.
#
#   tools/run-profile.sh PROFILE --diagnose                    print the diagnostics
#   tools/run-profile.sh PROFILE --gui                         open the window on your desktop
#   tools/run-profile.sh PROFILE --screenshot PAGE OUT.png     screenshot under Xvfb
#        [--lang de|en] [--dark] [--wait SECONDS]
#
# PROFILE is a name from tests/profiles (without .json) or a path. Needs dbus-daemon; screenshots need
# Xvfb and ImageMagick (import). Developer tool, users don't need it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
ROOT_DIR="$PWD"
PY="${PYTHON:-python3}"

profile="$1"; shift
[[ -f "$profile" ]] || profile="tests/profiles/$profile.json"
mode="${1:---gui}"; shift || true
page="" out="" lang="en" dark="" wait=9
if [[ "$mode" == "--screenshot" ]]; then page="$1"; out="$2"; shift 2; fi
while [[ $# -gt 0 ]]; do
    case "$1" in
        --lang) lang="$2"; shift 2 ;;
        --dark) dark=1; shift ;;
        --wait) wait="$2"; shift 2 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
done

TMP="$(mktemp -d)"
PIDS=()
cleanup() { for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null || true; done; rm -rf "$TMP"; }
trap cleanup EXIT

"$PY" tools/mkprofile.py "$profile" "$TMP/root" >/dev/null
export TUXPILOT_SYSFS="$TMP/root/sys"
export XDG_CONFIG_HOME="$TMP/config" XDG_CACHE_HOME="$TMP/cache" XDG_DATA_HOME="$TMP/data"
export LANGUAGE="$lang" LANG="${lang}_$( [[ $lang == de ]] && echo DE || echo US ).UTF-8"
export NO_AT_BRIDGE=1 GSK_RENDERER=cairo GDK_BACKEND=x11

addr="$(dbus-daemon --session --fork --print-address=1 --print-pid=3 3>"$TMP/bus.pid")"
PIDS+=("$(cat "$TMP/bus.pid")")
export DBUS_SYSTEM_BUS_ADDRESS="$addr" DBUS_SESSION_BUS_ADDRESS="$addr"
"$PY" tools/fake_dbus.py "$profile" "$TUXPILOT_SYSFS" --animate > "$TMP/fake.log" 2>&1 &
PIDS+=($!)
for _i in $(seq 50); do grep -q READY "$TMP/fake.log" 2>/dev/null && break; sleep 0.1; done
grep -q READY "$TMP/fake.log" || { echo "fake services did not start:" >&2; cat "$TMP/fake.log" >&2; exit 1; }

case "$mode" in
    --diagnose)
        "$PY" "$ROOT_DIR/tuxpilot.py" --diagnose ;;
    --gui)
        unset GDK_BACKEND
        "$PY" "$ROOT_DIR/tuxpilot.py" ;;
    --screenshot)
        disp=":$((90 + RANDOM % 100))"
        Xvfb "$disp" -screen 0 1220x780x24 -nolisten tcp >/dev/null 2>&1 &
        PIDS+=($!)
        sleep 1
        export DISPLAY="$disp" TUXPILOT_PAGE="$page"
        [[ -n "$dark" ]] && export ADW_DEBUG_COLOR_SCHEME=prefer-dark
        "$PY" "$ROOT_DIR/tuxpilot.py" > "$TMP/app.log" 2>&1 &
        app=$!
        PIDS+=($app)
        sleep "$wait"
        mkdir -p "$(dirname "$out")"
        import -window root "$out"
        kill "$app" 2>/dev/null || true
        if grep -q "error on page" "$TMP/app.log"; then cat "$TMP/app.log" >&2; exit 1; fi
        echo "$out" ;;
    *) echo "unknown mode $mode" >&2; exit 2 ;;
esac
