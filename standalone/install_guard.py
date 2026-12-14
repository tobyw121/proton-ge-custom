#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the explicitly retained guard from the single GE-Wine package payload."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


FILES = ('ge_wine_guard.py', 'ge_wine_control.py', 'ge_wine_sessions.py',
         'guard-maintainer.sh', 'guard-uninstall.sh', 'ge-wine-guard.service')
BASE = Path('/var/lib/ge-wine-guard')
UNIT = Path('/etc/systemd/user/ge-wine-guard.service')


def directory(path):
    # Never follow a pre-existing directory link while provisioning as root.
    for parent in (*reversed(path.parents), path):
        if parent.is_symlink():
            raise ValueError(f'Guard-Pfad ist ein symbolischer Link: {parent}')
    path.mkdir(parents=True, exist_ok=True)
    if path.stat().st_uid != os.geteuid():
        raise ValueError(f'Guard-Verzeichnis gehört einem anderen Benutzer: {path}')
    path.chmod(0o755)


def publish(path, data, mode):
    directory(path.parent)
    if path.is_symlink():
        raise ValueError(f'Guard-Datei ist ein symbolischer Link: {path}')
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            os.fchmod(output.fileno(), mode)
            output.write(data)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install(payload, root=Path('/')):
    """root permits staging/tests without touching the actual host or user services."""
    root = Path(root).absolute()
    payload = Path(payload)
    sources = {}
    # Read the complete payload before publishing any part of an upgrade.
    for name in FILES:
        source = payload/name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f'Guard-Installationsdatei fehlt oder ist verlinkt: {name}')
        sources[name] = source.read_bytes()
    base = root/BASE.relative_to('/')
    directory(base)
    for name in ('ge_wine_guard.py', 'ge_wine_control.py', 'ge_wine_sessions.py'):
        publish(base/'runtime'/name, sources[name], 0o644)
    publish(base/'guard-maintainer.sh', sources['guard-maintainer.sh'], 0o755)
    publish(base/'uninstall', sources['guard-uninstall.sh'], 0o755)
    publish(base/'ge-wine-guard',
            b'#!/bin/sh\nexec /usr/bin/python3 /var/lib/ge-wine-guard/runtime/ge_wine_guard.py "$@"\n', 0o755)
    publish(root/UNIT.relative_to('/'), sources['ge-wine-guard.service'], 0o644)
    print('GE-Wine: integrierter Guard unter /var/lib/ge-wine-guard eingerichtet.\n'
          'Er bleibt nach Entfernen/Purgen von GE-Wine aktiv. Vollständig entfernen:\n'
          'sudo /var/lib/ge-wine-guard/uninstall', flush=True)
    if root == Path('/'):
        subprocess.run(['/bin/sh', str(base/'guard-maintainer.sh'), 'configure'], check=True)
    return base


def main(argv=None):
    parser = argparse.ArgumentParser(description='Integrierten, bei Deinstallation erhaltenen Guard einrichten.')
    parser.add_argument('--payload', type=Path, default=Path('/usr/share/ge-wine/guard'))
    parser.add_argument('--root', type=Path, default=Path('/'), help='Abweichendes Staging-Verzeichnis (ohne Dienstaktivierung)')
    options = parser.parse_args(argv)
    if options.root.absolute() == Path('/') and os.geteuid() != 0:
        parser.error('Die systemweite Einrichtung benötigt Rootrechte.')
    install(options.payload, options.root)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
