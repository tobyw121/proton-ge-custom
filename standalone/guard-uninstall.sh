#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Explicit removal, deliberately independent of apt remove/purge ge-wine.
set -eu
remove_guard() {
  case "${1:-}" in
    --help|-h) echo 'Entfernt den erhaltenen GE-Wine-Guard samt systemd-Benutzerdienst.'; return 0 ;;
    '') ;;
    *) echo 'Aufruf: sudo /var/lib/ge-wine-guard/uninstall' >&2; return 2 ;;
  esac
  if [ "$(id -u)" != 0 ]; then
    echo 'Bitte mit sudo /var/lib/ge-wine-guard/uninstall ausführen.' >&2
    return 1
  fi
  base=/var/lib/ge-wine-guard
  if [ -L "$base" ]; then echo 'Guard-Verzeichnis darf kein symbolischer Link sein.' >&2; return 1; fi
  sh "$base/guard-maintainer.sh" remove
  rm -f -- /etc/systemd/user/ge-wine-guard.service
  sh "$base/guard-maintainer.sh" reload
  echo 'GE-Wine-Guard und sein Dienst werden vollständig entfernt.'
  # This function is already parsed in memory before removing its own file.
  rm -rf -- "$base"
}
remove_guard "$@"
