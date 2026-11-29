# SPDX-License-Identifier: GPL-3.0-or-later
"""Export a live recording with a SQLite backup, never a torn copy of its database."""
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import zipfile


def export_recording(directory, destination):
    root=Path(directory).expanduser().resolve()
    metadata=json.loads((root/'session.json').read_text())
    if metadata.get('schema')!=1:raise ValueError('Kein unterstützter GE-Wine-Logordner.')
    output=Path(destination).expanduser().absolute()
    if output.resolve().is_relative_to(root):raise ValueError('ZIP außerhalb des Logordners speichern.')
    output.parent.mkdir(parents=True,exist_ok=True)
    manifest=dict(created=datetime.now().astimezone().isoformat(),source_state=metadata.get('deduplication',{}).get('state'),
                  database='SQLite online backup; no raw live database copy',
                  coverage='per-file bounded snapshots, not a single atomic instant across all files',files=[])
    with tempfile.TemporaryDirectory(prefix='ge-wine-export-') as temporary:
        database=Path(temporary)/'dedup.sqlite3'
        source=sqlite3.connect((root/'dedup.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
        target=sqlite3.connect(database)
        deadline=time.monotonic()+20
        def progress(status,remaining,total):
            if time.monotonic()>deadline:raise OSError('SQLite-Sicherung überschreitet das Zeitlimit; bitte erneut versuchen.')
        try:source.backup(target,pages=256,progress=progress,sleep=.01)
        except sqlite3.Error as error:raise OSError('SQLite-Sicherung fehlgeschlagen: '+str(error)) from error
        finally:target.close();source.close()
        database.chmod(0o600)
        name=None
        try:
            with tempfile.NamedTemporaryFile(dir=output.parent,delete=False) as temp:name=Path(temp.name)
            with zipfile.ZipFile(name,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
                for path in sorted(root.rglob('*')):
                    relative=path.relative_to(root)
                    if relative==Path('export.json'):continue
                    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent!=root and root in parent.parents):continue
                    if not path.is_file() or path.suffix not in ('.log','.jsonl','.json'):continue
                    with path.open('rb') as reader:
                        length=os.fstat(reader.fileno()).st_size;left=length;last=b''
                        with archive.open(str(Path(root.name)/relative),'w',force_zip64=True) as writer:
                            while left:
                                chunk=reader.read(min(left,1024*1024))
                                if not chunk:raise OSError(f'Quelldatei wurde beim Sichern gekürzt: {relative}')
                                writer.write(chunk);left-=len(chunk);last=chunk[-1:]
                        manifest['files'].append(dict(file=str(relative),bytes=length,
                                                      trailing_partial_line=bool(length and path.suffix in ('.log','.jsonl') and last!=b'\n')))
                archive.write(database,str(Path(root.name)/'dedup.sqlite3'))
                archive.writestr(str(Path(root.name)/'export.json'),json.dumps(manifest,ensure_ascii=False,indent=2))
            os.replace(name,output)
            return str(output)
        finally:
            if name is not None:name.unlink(missing_ok=True)
