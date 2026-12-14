#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Called by the integrated installer/explicit uninstaller, never by apt removal.
set -eu
action=${1:-}
if ! command -v systemctl >/dev/null 2>&1; then exit 0; fi
case "$action" in
  configure) operation=restart; systemctl --global enable ge-wine-guard.service >/dev/null 2>&1 || true ;;
  remove|deconfigure) operation=stop; systemctl --global disable ge-wine-guard.service >/dev/null 2>&1 || true ;;
  reload) operation= ;;
  *) exit 0 ;;
esac
# Enable on future logins and start/stop existing real user managers as well.
for runtime in /run/user/[0-9]*; do
  [ -S "$runtime/bus" ] || continue
  user_id=${runtime##*/}
  user_name=$(getent passwd "$user_id" | cut -d: -f1)
  [ -n "$user_name" ] || continue
  runuser -u "$user_name" -- env XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    systemctl --user daemon-reload >/dev/null 2>&1 || true
  [ -n "$operation" ] || continue
  runuser -u "$user_name" -- env XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    systemctl --user "$operation" ge-wine-guard.service >/dev/null 2>&1 || true
done
