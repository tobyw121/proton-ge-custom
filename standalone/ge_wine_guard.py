#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Independent, visible per-user service for cooperative GE-Wine release control."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import threading
import time

from ge_wine_control import CONTROL_URL, INTERVAL, ReleaseBlocked, fetch_switch
from ge_wine_sessions import identity, records_directory, stop_all


def state_path():
    return records_directory().parent / 'guard.json'


class Guard:
    def __init__(self):
        self.done = threading.Event()
        self.next_check = 0
        self.blocked = True
        self.reason = 'Noch keine gültige GitHub-Freigabe.'
        self.state = dict(schema=1, active=True, pid=os.getpid(), start=identity(os.getpid()),
                          endpoint=CONTROL_URL, interval_seconds=INTERVAL)

    def save(self):
        self.state.update(blocked=self.blocked, reason=self.reason)
        path = state_path()
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as output:
                temporary = Path(output.name)
                json.dump(self.state, output, ensure_ascii=False)
                output.write('\n')
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def step(self):
        current = time.monotonic()
        if current >= self.next_check:
            previous = (self.blocked, self.reason)
            try:
                self.blocked = fetch_switch() == 1
                self.reason = 'GitHub-Schalter disabled=1.' if self.blocked else 'GitHub-Freigabe disabled=0.'
            except ReleaseBlocked as error:
                self.blocked = True
                self.reason = str(error)
            self.next_check = current + INTERVAL
            self.state['checked_at'] = datetime.now(timezone.utc).isoformat()
            self.save()
            if previous != (self.blocked, self.reason):
                print(self.reason, flush=True)
        if self.blocked:
            # Uses registered session tokens and PID start identities, never a generic
            # wine/python process name. Older GE-Wine versions share this protocol.
            count = stop_all()
            if count:
                print(f'GE-Wine-Guard: {count} erkannte Sitzungen beendet.', flush=True)

    def run(self):
        print('GE-Wine-Guard aktiv: GitHub-Prüfung alle 10 Sekunden; '
              'Sperre/Netzfehler beendet erkannte GE-Wine-Sitzungen. '
              'Verwaltung: systemctl --user status ge-wine-guard.service', flush=True)
        try:
            while not self.done.is_set():
                try:
                    self.step()
                except OSError as error:
                    print(f'GE-Wine-Guard: lokale Überwachung fehlgeschlagen: {error}',
                          file=sys.stderr, flush=True)
                self.done.wait(1)
        finally:
            self.state['active'] = False
            self.save()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Integrierter GE-Wine-Sperrdienst (Linux/systemd).')
    parser.add_argument('--status', action='store_true', help='Status dieser Benutzersitzung als JSON anzeigen')
    options = parser.parse_args(argv)
    if options.status:
        try:
            state = json.loads(state_path().read_text())
            state['active'] = (state.get('active') is True and type(state.get('pid')) is int
                               and state['pid'] > 1 and identity(state['pid']) == state.get('start'))
        except (OSError, ValueError, TypeError, AttributeError):
            state = dict(active=False, blocked=None, reason='Kein lesbarer Dienststatus.')
        print(json.dumps(state, ensure_ascii=False))
        return 0 if state['active'] else 1
    guard = Guard()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: guard.done.set())
    guard.run()
    return 0


if __name__ == '__main__':
    sys.exit(main())
