# SPDX-License-Identifier: GPL-3.0-or-later
"""Disk-backed log deduplication; Wine envelopes are excluded from content fingerprints."""
from datetime import datetime
from collections import OrderedDict
import fcntl
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import tempfile
import threading
import time

ANSI = re.compile(rb'\x1b\[[0-?]*[ -/]*[@-~]')
ISO = re.compile(rb'^\[(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\]\s*')
WINE = re.compile(rb'^(\d+\.\d+):(?=[0-9a-fA-F]{4,16}:)')
WINE_ENVELOPE = re.compile(rb'^(?:[0-9a-fA-F]{4,16}:){1,2}(?=(?:trace|warn|err|fixme):)')
CHANNEL = re.compile(rb'^(\[(?:stdout|stderr|ge-wine)\] )')


def now():
    return datetime.now().astimezone().isoformat(timespec='microseconds')


def canonical(line, console=False, structured=False):
    """Ignore Wine timestamp/PID/TID envelopes; retain severity, channel and payload exactly."""
    line = line.rstrip(b'\r\n')
    if structured:
        try:
            event = json.loads(line)
            if isinstance(event, dict) and 'event' in event:
                stamp = event.pop('time', None)
                return json.dumps(event, sort_keys=True, ensure_ascii=False).encode(), stamp
        except (ValueError, UnicodeError):
            pass
    value = ANSI.sub(b'', line)
    runtime_stamp = None
    match = ISO.match(value)
    if match:
        runtime_stamp = match[1].decode('ascii'); value = value[match.end():]
    prefix = b''
    if console:
        match = CHANNEL.match(value)
        if match:
            prefix = match[1]; value = value[match.end():]
    # Console messages may themselves carry a runtime timestamp.
    envelope = value
    match = ISO.match(value) or WINE.match(value)
    if match:
        runtime_stamp = match[1].decode('ascii'); value = value[match.end():]
    value = WINE_ENVELOPE.sub(b'', value, count=1)
    if re.match(rb'^trace:(?:keyboard|dinput|event|x11drv):',value):
        # Repeated key/focus events at different times are distinct evidence, not spam.
        return prefix + envelope, runtime_stamp
    return prefix + value, runtime_stamp


def is_api_trace(payload):
    value=payload.rstrip(b'\r\n')
    if b'Call ' not in value and b'CALL ' not in value and b'Ret ' not in value and b'RET ' not in value and b'relay:' not in value and b'snoop:' not in value:return False
    value=ANSI.sub(b'',value)
    match=ISO.match(value)
    if match:value=value[match.end():]
    match=CHANNEL.match(value)
    if match:value=value[match.end():]
    match=ISO.match(value) or WINE.match(value)
    if match:value=value[match.end():]
    return bool(re.match(rb'^(?:(?:[0-9a-fA-F]{4,16}:){1,2})?(?:trace:(?:relay|snoop):)',value)
                or re.match(rb'^(?:[0-9a-fA-F]{4,16}:){1,2}\x01?(?:Call|CALL|Ret|RET)\s+\S+\(',value))


class LogIndex:
    """Store fingerprints and counters in SQLite, not an unbounded RAM set."""
    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.RLock()
        self.pending = 0
        self.cache = OrderedDict()
        self.guard = os.open(self.root/'.dedup.lock',os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC,0o600)
        try:
            fcntl.flock(self.guard,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            os.close(self.guard)
            raise ValueError('Diese Aufzeichnung ist bereits geöffnet oder wird verarbeitet.') from error
        path = self.root / 'dedup.sqlite3'
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            os.close(fd)
            self.connection = sqlite3.connect(path, check_same_thread=False)
            self.connection.execute('PRAGMA synchronous=NORMAL')
            self.connection.execute('PRAGMA cache_size=-2048')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY, file TEXT NOT NULL, digest BLOB NOT NULL,
                line INTEGER NOT NULL, count INTEGER NOT NULL, first_seen TEXT, last_seen TEXT,
                first_runtime_timestamp TEXT, last_runtime_timestamp TEXT, UNIQUE(file,digest))''')
            self.connection.execute('CREATE INDEX IF NOT EXISTS message_counts ON messages(count)')
            self.connection.execute('''CREATE TABLE IF NOT EXISTS files (
                file TEXT PRIMARY KEY, size INTEGER, mtime_ns INTEGER)''')
            self.connection.execute('CREATE TABLE IF NOT EXISTS raw_traces (file TEXT PRIMARY KEY,lines INTEGER NOT NULL)')
            self.raw_counts=dict(self.connection.execute('SELECT file,lines FROM raw_traces'))
            self.raw_dirty=set()
        except (sqlite3.Error,OSError) as error:
            if hasattr(self,'connection'):
                self.connection.close()
            os.close(self.guard)
            raise OSError('Log-Index konnte nicht geöffnet werden: ' + str(error)) from error

    def execute(self, query, parameters=()):
        try:
            return self.connection.execute(query, parameters)
        except sqlite3.Error as error:
            raise OSError('Log-Index fehlgeschlagen: ' + str(error)) from error

    def flush_cached(self, key, value):
        if value[0]:
            self.execute('UPDATE messages SET count=count+?,last_seen=?,last_runtime_timestamp=? WHERE file=? AND digest=?',
                         (*value,*key))
            value[0] = 0

    def commit(self):
        with self.lock:
            try:
                for key,value in self.cache.items():self.flush_cached(key,value)
                for file in self.raw_dirty:
                    self.execute('INSERT OR REPLACE INTO raw_traces VALUES (?,?)',(file,self.raw_counts.get(file,0)))
                self.connection.commit();self.pending=0;self.raw_dirty.clear()
            except sqlite3.Error as error:raise OSError('Log-Index konnte nicht gespeichert werden: '+str(error)) from error

    def reset_raw(self, file):
        with self.lock:self.raw_counts[file]=0;self.raw_dirty.add(file)

    def record_raw(self, file):
        with self.lock:
            self.raw_counts[file]=self.raw_counts.get(file,0)+1;self.raw_dirty.add(file)
        return True

    def record(self, file, payload, line, structured=False):
        if not structured and is_api_trace(payload):return self.record_raw(file)
        key, runtime_stamp = canonical(payload, console=file=='console.log', structured=structured)
        digest = hashlib.sha256(key).digest()
        seen = now()
        with self.lock:
            cache_key = (file,digest)
            cached = self.cache.get(cache_key)
            if cached is not None:
                cached[0] += 1; cached[1:] = [seen,runtime_stamp]
                self.cache.move_to_end(cache_key)
                unique = False
            else:
                row = self.execute('''INSERT INTO messages
                    (file,digest,line,count,first_seen,last_seen,first_runtime_timestamp,last_runtime_timestamp)
                    VALUES (?,?,?,1,?,?,?,?) ON CONFLICT(file,digest) DO UPDATE SET
                    count=count+1,last_seen=excluded.last_seen,last_runtime_timestamp=excluded.last_runtime_timestamp
                    RETURNING count''', (file,digest,line,seen,seen,runtime_stamp,runtime_stamp)).fetchone()
                unique = row[0] == 1
                self.cache[cache_key] = [0,seen,runtime_stamp]
                if len(self.cache)>2048:
                    old_key,old_value = self.cache.popitem(last=False)
                    self.flush_cached(old_key,old_value)
            self.pending += 1
            if self.pending >= 1024:
                self.commit()
            return unique

    def checkpoint(self, file):
        info = (self.root / file).stat()
        self.execute('INSERT OR REPLACE INTO files VALUES (?,?,?)',(file,info.st_size,info.st_mtime_ns))
        self.commit()

    def compact(self, path):
        """Only call after checking writers; atomic replace preserves the original on error."""
        path = Path(path)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            return
        file = str(path.relative_to(self.root))
        previous = self.execute('SELECT size,mtime_ns FROM files WHERE file=?',(file,)).fetchone()
        if previous == (info.st_size, info.st_mtime_ns):
            return
        # A replaced/modified file is a new generation, rather than a second reading of old messages.
        self.commit()
        for key in [key for key in self.cache if key[0]==file]:
            del self.cache[key]
        self.execute('DELETE FROM messages WHERE file=?',(file,))
        self.reset_raw(file)
        temporary = None
        try:
            with path.open('rb') as source, tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                temporary = Path(output.name)
                kept = 0
                for raw in source:
                    if self.record(file, raw, kept+1, structured=file=='events.jsonl'):
                        output.write(raw); kept += 1
            current = path.stat()
            if (current.st_dev,current.st_ino,current.st_size,current.st_mtime_ns) != (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns):
                raise OSError(f'Logdatei wurde während der Kompaktierung verändert: {path}')
            os.replace(temporary, path)
            self.checkpoint(file)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def export(self, pending=(), live_files=()):
        with self.lock:
            return self._export(pending, set(live_files))

    def _export(self, pending, live_files):
        self.commit()
        target = self.root / 'repetitions.jsonl'
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w',dir=self.root,encoding='utf-8',delete=False) as output:
                temporary = Path(output.name)
                rows = self.execute('''SELECT id,file,line,count,first_seen,last_seen,
                    first_runtime_timestamp,last_runtime_timestamp FROM messages WHERE count>1 ORDER BY id''')
                keys = ('id','file','line','count','first_seen','last_seen','first_runtime_timestamp','last_runtime_timestamp')
                for row in rows:
                    entry = dict(zip(keys,row))
                    entry['line_reference'] = 'raw-live' if entry['file'] in live_files else 'compact'
                    output.write(json.dumps(entry,ensure_ascii=False)+'\n')
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary,target)
            descriptor = os.open(self.root,os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                try:
                    os.fsync(descriptor)
                except OSError as error:
                    if sys.platform!='darwin' or error.errno not in (errno.EINVAL,errno.ENOTSUP):
                        raise
            finally:
                os.close(descriptor)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        totals = self.execute('SELECT COUNT(*),COALESCE(SUM(count),0) FROM messages').fetchone()
        raw=sum(self.raw_counts.values())
        return dict(version=1, unique_lines=totals[0]+raw, total_lines=totals[1]+raw, raw_api_lines=raw,
                    suppressed_lines=totals[1]-totals[0], pending=list(pending),
                    repetitions_file='repetitions.jsonl', index_file='dedup.sqlite3')

    def close(self):
        try:
            self.commit()
        finally:
            self.connection.close()
            os.close(self.guard)


class LiveLogReader:
    """Read only complete new lines; never rewrite files still owned by a runtime."""
    def __init__(self, index):
        self.index = index
        self.positions = {}
        self.cursor = 0

    def scan(self, paths, max_bytes=8*1024*1024, max_seconds=2):
        remaining = max_bytes
        deadline = time.monotonic()+max_seconds
        pending = []; errors = []
        paths = sorted(paths)
        if paths:
            self.cursor %= len(paths)
            paths = paths[self.cursor:]+paths[:self.cursor]
            self.cursor += 1
        for path in paths:
            if path.is_symlink():
                continue
            file = str(path.relative_to(self.index.root))
            try:
                fd = os.open(path,os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
                with os.fdopen(fd,'rb') as source:
                    info = os.fstat(source.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                        continue
                    position = self.positions.get(file)
                    changed = (position is None or position['identity'] != (info.st_dev,info.st_ino)
                               or info.st_size < position['offset'])
                    if position is not None and not changed and position['head']:
                        changed = source.read(len(position['head'])) != position['head']
                    if changed:
                        with self.index.lock:
                            self.index.commit()
                            for key in [key for key in self.index.cache if key[0]==file]:
                                del self.index.cache[key]
                            self.index.execute('DELETE FROM messages WHERE file=?',(file,))
                            self.index.reset_raw(file)
                        position = dict(identity=(info.st_dev,info.st_ino),offset=0,lines=0,head=b'')
                        self.positions[file] = position
                    if not position['head'] and info.st_size:
                        source.seek(0); position['head'] = source.read(min(info.st_size,4096))
                    source.seek(position['offset'])
                    while remaining > 0 and time.monotonic() < deadline:
                        raw = source.readline(min(remaining,1024*1024))
                        remaining -= len(raw)
                        if not raw or not raw.endswith(b'\n'):
                            break  # Keep partial EOF lines for the next snapshot.
                        self.index.record(file,raw,position['lines']+1)
                        position['offset'] += len(raw); position['lines'] += 1
                    if position['offset'] < os.fstat(source.fileno()).st_size:
                        pending.append(file)
            except OSError as error:
                errors.append(dict(file=file,error=str(error)))
                pending.append(file)
        return pending,errors


def open_writers(root):
    """Best-effort /proc check, including writers which outlive the launcher."""
    if sys.platform=='darwin':
        from ge_wine_macos_runtime import open_log_writers
        return open_log_writers(root)
    root = str(Path(root).resolve()) + '/'
    writers = set()
    for process in Path('/proc').iterdir():
        if not process.name.isdigit():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            for fd in (process/'fd').iterdir():
                try:
                    if not os.readlink(fd).startswith(root):
                        continue
                    flags = next(line.split()[1] for line in (process/'fdinfo'/fd.name).read_text().splitlines() if line.startswith('flags:'))
                    if int(flags,8) & os.O_ACCMODE:
                        info = fd.stat(); writers.add((info.st_dev,info.st_ino))
                except (OSError,ValueError,StopIteration):
                    continue
        except OSError:
            continue
    return writers


def compact_files(index, paths):
    writers = open_writers(index.root)
    pending = []
    for path in sorted(paths):
        if path.is_symlink() or not path.is_file():
            continue
        info = path.stat()
        if (info.st_dev,info.st_ino) in writers:
            pending.append(str(path.relative_to(index.root)))
            continue
        index.compact(path)
    return pending


def compact_recording(directory):
    """Upgrade a finished legacy recording, or retry files which still had writers."""
    root = Path(directory).expanduser().resolve()
    metadata_path = root/'session.json'
    if not metadata_path.is_file() or metadata_path.is_symlink():
        raise ValueError('Einen datierten GE-Wine-Logordner mit session.json angeben.')
    metadata = json.loads(metadata_path.read_text())
    if metadata.get('schema') != 1 or not isinstance(metadata.get('session'),str):
        raise ValueError('Kein unterstützter GE-Wine-Logordner.')
    writers = open_writers(root)
    for name in ('console.log','events.jsonl','dedup.sqlite3'):
        path = root/name
        if path.exists():
            info = path.stat()
            if (info.st_dev,info.st_ino) in writers:
                raise ValueError('Diese Aufzeichnung ist noch geöffnet. Zuerst die GE-Wine-Sitzung beenden.')
    index = LogIndex(root)
    try:
        paths = [path for path in root.rglob('*.log') if not path.is_symlink()]
        if (root/'events.jsonl').is_file():
            paths.append(root/'events.jsonl')
        pending = compact_files(index, paths)
        summary = index.export(pending,live_files=pending)
        metadata['deduplication'] = summary
        with tempfile.NamedTemporaryFile(mode='w',dir=root,encoding='utf-8',delete=False) as output:
            temporary = Path(output.name)
            try:
                json.dump(metadata,output,ensure_ascii=False,indent=2)
                output.flush()
                os.replace(temporary,metadata_path)
            finally:
                temporary.unlink(missing_ok=True)
        return summary
    finally:
        index.close()
