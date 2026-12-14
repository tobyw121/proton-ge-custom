# SPDX-License-Identifier: GPL-3.0-or-later
"""Append post-session observations without reopening a live RunLog or losing its index."""
from datetime import datetime
import json
import os
from pathlib import Path
import stat
import tempfile

from ge_wine_dedup import LogIndex


def append_closed_marker(directory, kind, source='GUI after session end', **fields):
    if kind not in ('working','input-bug','gameguard-2'):
        raise ValueError('Unbekannte Diagnosemarkierung.')
    root=Path(directory).expanduser().absolute()
    if root.is_symlink() or root.stat().st_uid!=os.getuid():
        raise ValueError('Kein eigener GE-Wine-Logordner.')
    metadata_file=root/'session.json'
    if metadata_file.is_symlink() or metadata_file.stat().st_size>1024*1024:
        raise ValueError('Ungültige Sitzungsmetadaten.')
    metadata=json.loads(metadata_file.read_text())
    if not isinstance(metadata,dict) or metadata.get('schema')!=1 or not metadata.get('ended'):
        raise ValueError('Die Aufzeichnung läuft noch oder ist ungültig.')
    index=LogIndex(root)
    try:
        path=root/'postmortem.jsonl'
        fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
        with os.fdopen(fd,'r+b',buffering=0) as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):raise ValueError('Ungültige Markierungsdatei.')
            lines=sum(1 for _ in stream)
            row=dict(fields,time=datetime.now().astimezone().isoformat(timespec='milliseconds'),
                     event='user_marker',kind=kind,source=source,sequence=lines+1,
                     after_session_end=True,session=metadata['session'])
            data=(json.dumps(row,ensure_ascii=False)+'\n').encode()
            stream.write(data)
            os.fsync(stream.fileno())
            index.record('postmortem.jsonl',data,lines+1,structured=True)
            index.checkpoint('postmortem.jsonl')
        old=metadata.get('deduplication',{})
        summary=index.export(old.get('pending',()),live_files=old.get('pending',()))
        metadata['deduplication']={**old,**summary,'updated_at':row['time']}
        metadata['post_session_markers']=lines+1
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',dir=root,delete=False) as output:
                temporary=Path(output.name);json.dump(metadata,output,ensure_ascii=False)
            os.replace(temporary,metadata_file)
        finally:
            if temporary is not None:temporary.unlink(missing_ok=True)
        return row
    finally:index.close()
