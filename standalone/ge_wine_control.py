# SPDX-License-Identifier: GPL-3.0-or-later
"""Transparent, fail-closed release gate; not a tamper-proof DRM mechanism."""
import json
import ssl
import sys
import threading
import time
from urllib.request import Request, urlopen


CONTROL_URL = ('https://raw.githubusercontent.com/tobyw121/proton-ge-custom/'
               'codex/ge-wine-actions/standalone/ge-wine-control.json')
INTERVAL = 10
TIMEOUT = 3
MAX_BYTES = 4096


class ReleaseBlocked(ValueError):
    pass


def fetch_switch():
    # Avoid a local/shared cached "0" overriding a subsequently published "1".
    request = Request(CONTROL_URL + '?check=' + str(time.time_ns()), headers={
        'Cache-Control': 'no-cache, no-store', 'Pragma': 'no-cache',
        'User-Agent': 'GE-Wine-release-control', 'Accept': 'application/json'})
    try:
        context = None
        if sys.platform == 'darwin':
            # Frozen macOS applications cannot rely on the build Python's CA path.
            import certifi
            context = ssl.create_default_context(cafile=certifi.where())
        with urlopen(request, timeout=TIMEOUT, context=context) as response:
            if response.status != 200 or not response.geturl().startswith('https://raw.githubusercontent.com/'):
                raise ValueError('Ungültige GitHub-Antwort')
            payload = response.read(MAX_BYTES + 1)
        if len(payload) > MAX_BYTES:
            raise ValueError('Steuerdatei zu groß')
        value = json.loads(payload)
        if (not isinstance(value, dict) or type(value.get('schema')) is not int
                or value['schema'] != 1 or type(value.get('disabled')) is not int
                or value['disabled'] not in (0, 1)):
            raise ValueError('Ungültiges Steuerformat')
        return value['disabled']
    except Exception as error:
        # Remote text/HTML and proxy credentials must never be shown in diagnostics.
        raise ReleaseBlocked('GitHub-Freigabe nicht erreichbar oder ungültig. '
                             'GE-Wine bleibt bis zur erfolgreichen Prüfung gesperrt.') from error


class ReleaseGate:
    """Check before launching and every ten seconds; stop only this owned session."""
    def __init__(self, session, report):
        self.session = session
        self.report = report
        self.done = threading.Event()
        self.blocked = None
        self.thread = None

    def verify(self):
        if fetch_switch() == 1:
            raise ReleaseBlocked('GE-Wine wurde über den GitHub-Schalter gesperrt (disabled=1). '
                                 'Die GE-Wine-Sitzung wird beendet; neue Starts sind gesperrt.')

    def block(self, error):
        self.blocked = str(error)
        # Cancellation is set before any further launcher or prerequisite can run.
        self.session.cancelled.set()
        self.session.stop()
        try:
            self.report(self.blocked + '\n')
            if self.session.log:
                self.session.log.event('release_control_blocked', reason=self.blocked)
        except OSError:
            # A broken log/terminal must not reverse or delay the stop.
            pass

    def poll(self):
        next_check = time.monotonic() + INTERVAL
        while not self.done.wait(max(0, next_check - time.monotonic())):
            try:
                self.verify()
            except ReleaseBlocked as error:
                self.block(error)
                return
            # No parallel requests and no burst if a request takes longer than usual.
            current = time.monotonic()
            next_check += (int(max(0, current - next_check) // INTERVAL) + 1) * INTERVAL

    def check(self):
        if self.blocked:
            raise ReleaseBlocked(self.blocked)

    def __enter__(self):
        self.report('GitHub-Freigabe prüfen (verpflichtend, danach alle 10 Sekunden) …\n')
        try:
            self.verify()
        except ReleaseBlocked as error:
            self.block(error)
            raise
        if self.session.log:
            self.session.log.event('release_control_allowed', interval_seconds=INTERVAL,
                                   endpoint=CONTROL_URL, network_failure='deny and stop session')
        self.thread = threading.Thread(target=self.poll, name='ge-wine-release-control', daemon=True)
        self.thread.start()
        return self

    def __exit__(self, kind, value, traceback):
        self.done.set()
        if self.thread:
            self.thread.join()
        if self.blocked:
            raise ReleaseBlocked(self.blocked)
        return False
