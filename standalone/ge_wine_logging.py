# SPDX-License-Identifier: GPL-3.0-or-later
"""Private, per-launch logs. Sampling complements Wine's process trace."""
from datetime import datetime
import json
import os
from pathlib import Path
import threading
import tempfile
import sys
import time

from ge_wine_sessions import TAG, identity
from ge_wine_dedup import LogIndex, LiveLogReader, compact_files, is_api_trace


def timestamp():
    return datetime.now().astimezone().isoformat(timespec='microseconds')


REPETITIONS_INTERVAL = 20


class RunLog:
    def __init__(self, environment, command, directory, profile, token, full_trace=False, clock=time.monotonic, network_log=False, input_trace=False, auto_focus=True, overlay=True, overlay_pinned=True):
        prefix = Path(environment['WINEPREFIX'])
        prefix.mkdir(parents=True, exist_ok=True)
        base = prefix / 'logs'
        base.mkdir(exist_ok=True, mode=0o700)
        self.path = base / (datetime.now().strftime('%Y-%m-%d_%H-%M-%S_%f') + '_' + token[:8])
        self.path.mkdir(mode=0o700)
        self.lock = threading.RLock()
        self.streams = {}
        for name in ('events.jsonl', 'console.log', 'network.jsonl', 'input.jsonl', 'api-console.log'):
            fd = os.open(self.path / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            self.streams[name] = os.fdopen(fd, 'w', encoding='utf-8', buffering=65536 if name=='api-console.log' else 1)
        self.index = LogIndex(self.path)
        self.live_reader = LiveLogReader(self.index)
        self.clock = clock
        self.next_repetitions_export = self.clock()+REPETITIONS_INTERVAL
        self.lines = {name: 0 for name in self.streams}
        self.network_enabled = network_log
        self.network_known = {}
        self.next_network_sample = 0
        self.closed = False
        self.token = token
        self.prefixes = {str(prefix), str(prefix / 'pfx')}
        self.done = threading.Event()
        self.known = {}
        self.thread = None
        self.invocation_number = 0
        self.full_trace=full_trace
        self.api_seen=0;self.api_preview_at=self.clock()+1;self.api_flush_at=self.clock()+1
        self.input_trace = input_trace
        self.auto_focus = auto_focus
        self.overlay_enabled = overlay
        self.overlay_pinned=overlay_pinned
        self.overlay_anchor=None
        self.recovery_process=None
        self.input_sequence = 0
        self.input_thread = None
        self.focus_callback = None
        self.input_available = None
        self.input_error = None
        self.focus_commands = []
        self.input_environment = dict(environment)
        channels = '+timestamp,+pid,+tid,+process,+loaddll,+seh'
        if full_trace:
            channels += ',+thread,+module,+relay,+snoop'
        if input_trace:
            channels += ',+dinput,+event,+keyboard,+x11drv'
        previous = environment.get('WINEDEBUG', '').strip(',')
        environment.update(PROTON_LOG='1', PROTON_LOG_DIR=str(self.path),
                           DXVK_LOG_PATH=str(self.path), DXVK_LOG_LEVEL='info', UMU_LOG=environment.get('UMU_LOG','info'),
                           WINEDEBUG=','.join(part for part in (previous, channels) if part))
        self.metadata = dict(schema=1, started=timestamp(), session=token, prefix=str(prefix),
                             profile=profile, command=command, cwd=directory, full_trace=full_trace,
                             environment={key: value for key, value in environment.items()
                                          if key in {'WINEPREFIX', 'PROTONPATH', 'GAMEID', 'STORE', 'WINEDEBUG',
                                                     'PROTON_LOG', 'PROTON_LOG_DIR', 'DXVK_CONFIG', 'DXVK_HUD',
                                                     'DXVK_LOG_PATH', 'DXVK_LOG_LEVEL', 'UMU_LOG'}},
                             network_logging=dict(enabled=network_log,file='network.jsonl',interval_seconds=1,
                                                  coverage='sampled process-owned TCP/UDP endpoints and states; no packets, payloads or byte counters; short-lived sockets may be missed'),
                             deduplication_policy='per-file content; ignore ANSI, known timestamps and Wine envelope PID/TID; preserve payload and structured process identity; input traces keep timestamps/PIDs for chronology',
                             auto_focus=dict(enabled=auto_focus,policy='one game handover after keys released; helpers ignored; no request when already focused or unrelated foreground',backend='Linux/X11 EWMH; window manager decides'),
                             overlay=dict(enabled=overlay,available=None,pinned=overlay_pinned,position='top-center; retained above dialogs and after game window destruction',backend='external X11 window; override-redirect; no keyboard focus or injection'),
                             input_logging=dict(file='input.jsonl',input_trace=input_trace,interval_seconds=.1,available=None,error=None,session_type=environment.get('XDG_SESSION_TYPE','unknown'),
                                                coverage='X11 owned-window focus and sampled movement-key counts; no text or foreign-window keys by default; native Wayland/macOS unsupported; brief transitions may be missed',
                                                ordering='input sequence is retained; real transitions are never collapsed'),
                             api_recording=dict(console_file='api-console.log',preview='first eight lines, then at most one count update per second',index='per-file counters instead of per-call SQLite rows; all recognized relay/snoop lines retained',wine_overhead='native tracing cost is not eliminated'),
                             backend_log_layout='calls/NNNN/',
                             coverage='stdout/stderr, direct launches, Wine debug channels; ' + ('macOS' if sys.platform=='darwin' else 'Linux') + ' process sampling every 250 ms; no kernel syscall trace')
        self._metadata()
        self.event('recording_start', profile=profile)
        self.publish_repetitions(scan_native=False)
        self.prune_logs()

    def prune_logs(self):
        try:
            from ge_wine_retention import prune_recordings
            self.metadata['retention']=prune_recordings(self.path.parent,protected=[self.path])
        except (OSError,ValueError) as error:
            self.metadata['retention']=dict(keep_completed=5,error=str(error))
        self._metadata()

    def _metadata(self):
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path, encoding='utf-8', delete=False) as output:
                temporary = Path(output.name)
                json.dump(self.metadata, output, ensure_ascii=False, indent=2)
            os.replace(temporary, self.path / 'session.json')
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def event(self, event, **fields):
        with self.lock:
            text = json.dumps(dict(time=timestamp(), event=event, **fields), ensure_ascii=False) + '\n'
            if self.index.record('events.jsonl',text.encode(),self.lines['events.jsonl']+1,structured=True):
                self.streams['events.jsonl'].write(text)
                self.lines['events.jsonl'] += 1

    def console(self, source, text):
        visible = []
        with self.lock:
            for part in text.splitlines(keepends=True):
                payload = f'[{source}] {part.rstrip(chr(10)+chr(13))}'
                encoded=payload.encode('utf-8')
                if is_api_trace(encoded):
                    self.index.record_raw('api-console.log')
                    self.streams['api-console.log'].write(payload+'\n');self.lines['api-console.log']+=1
                    self.api_seen+=1
                    if self.api_seen<=8:visible.append(part)
                    elif self.clock()>=self.api_preview_at:
                        visible.append(f'API-Aufzeichnung: {self.api_seen} Zeilen vollständig in api-console.log.\n')
                        self.api_preview_at=self.clock()+1
                    continue
                if self.index.record('console.log',encoded,self.lines['console.log']+1):
                    self.streams['console.log'].write(f'[{timestamp()}] {payload}\n')
                    self.lines['console.log'] += 1
                    visible.append(part)
        return ''.join(visible)

    def invocation(self, environment):
        with self.lock:
            self.invocation_number += 1
            parent = self.path / 'calls'
            parent.mkdir(exist_ok=True, mode=0o700)
            directory = parent / f'{self.invocation_number:04d}'
            directory.mkdir(mode=0o700)
            environment.update(PROTON_LOG_DIR=str(directory), DXVK_LOG_PATH=str(directory))
            return str(directory)

    def snapshot(self):
        current = {}
        if sys.platform=='darwin':
            from ge_wine_macos_runtime import process_snapshot
            current = process_snapshot(self.token,self.prefixes)
        else:
            for path in Path('/proc').iterdir():
                if not path.name.isdigit():
                    continue
                pid = int(path.name)
                stamp = identity(pid)
                if stamp is None:
                    continue
                try:
                    # Do not persist the rest of the environment (credentials, cookies, etc.).
                    entries = (path / 'environ').read_bytes().split(b'\0')
                    tagged = (TAG + '=' + self.token).encode() in entries
                    in_prefix = any(('WINEPREFIX=' + prefix).encode() in entries for prefix in self.prefixes)
                    if not (tagged or in_prefix):
                        continue
                    stat = (path / 'stat').read_text().rsplit(') ', 1)[1].split()
                    command = [part.decode('utf-8', 'replace') for part in (path / 'cmdline').read_bytes().split(b'\0') if part]
                    name = (path / 'comm').read_text().strip()
                    try:
                        executable = os.readlink(path / 'exe')
                    except OSError:
                        executable = None
                    if identity(pid) != stamp:
                        continue
                    key = (pid, stamp)
                    current[key] = dict(pid=pid, start_ticks=stamp, parent=int(stat[1]), name=name,
                                        command=command, executable=executable,
                                        association='session' if tagged else 'shared-prefix')
                except (OSError, ValueError, IndexError):
                    continue
        for key, row in current.items():
            if key not in self.known:
                self.event('process_observed', **row)
            elif row != self.known[key]:
                self.event('process_changed', **row)
        for key, row in self.known.items():
            if key not in current:
                self.event('process_no_longer_observed', pid=row['pid'], start_ticks=row['start_ticks'])
        self.known = current
        if self.network_enabled and self.clock() >= self.next_network_sample:
            self.snapshot_network(current)
            self.next_network_sample = self.clock()+1

    def input_event(self, event, **fields):
        with self.lock:
            self.input_sequence += 1
            row=dict(time=timestamp(),event=event,sequence=self.input_sequence,**fields)
            text=json.dumps(row,ensure_ascii=False)+'\n'
            # Sequence distinguishes real repeats in a diagnostic timeline from log spam.
            self.index.record('input.jsonl',text.encode(),self.lines['input.jsonl']+1,structured=True)
            self.streams['input.jsonl'].write(text)
            self.lines['input.jsonl']+=1
            return row

    def mark(self, kind, source='GUI click; marks observation time, not exact onset', **fields):
        if kind not in ('input-bug','gameguard-2','working'):raise ValueError('Unbekannte Diagnosemarkierung.')
        if self.closed or self.done.is_set():raise ValueError('Die Aufzeichnung ist beendet.')
        return self.input_event('user_marker',kind=kind,source=source,**fields)

    def request_focus(self):
        if self.closed or self.done.is_set():raise ValueError('Keine laufende Aufzeichnung.')
        if self.input_available is False:raise ValueError(self.input_error or 'Fokusdiagnose nicht verfügbar.')
        with self.lock:self.focus_commands.append('activate')
        self.input_event('focus_request_queued',source='explicit user action')

    def monitor_input(self):
        probe=None;overlay=None
        try:
            if sys.platform!='linux':raise ValueError('Fokusdiagnose unterstützt hier nur Linux/X11.')
            from ge_wine_input import FocusProbe
            probe=FocusProbe(self.input_environment)
            self.input_available=True
            with self.lock:
                self.metadata['input_logging']['available']=True
                self._metadata()
            self.input_event('input_monitor_ready',display_backend='X11')
            if self.overlay_enabled:
                try:
                    from ge_wine_overlay import MarkerOverlay
                    def mark_overlay(kind,fields):
                        if self.done.is_set():return
                        try:self.mark(kind,source='overlay_button',**fields)
                        except ValueError:
                            if not self.done.is_set():raise
                    overlay=MarkerOverlay(probe,mark_overlay,pinned=self.overlay_pinned)
                    self.metadata['overlay']['available']=True
                    self.input_event('overlay_ready',window=overlay.window.id)
                except Exception as error:
                    self.metadata['overlay']['available']=False
                    self.input_event('overlay_unavailable',error=type(error).__name__+': '+str(error))
                with self.lock:self._metadata()
            previous=None;next_auto_focus=0;next_windows=0;known_windows={}
            while not self.done.is_set():
                processes=self.known.copy()
                with self.lock:commands=self.focus_commands[:];self.focus_commands.clear()
                for command in commands:
                    try:self.input_event('focus_request',**probe.activate(processes))
                    except (OSError,ValueError) as error:self.input_event('focus_request_failed',error=str(error))
                if self.auto_focus and time.monotonic()>=next_auto_focus:
                    next_auto_focus=time.monotonic()+.5
                    try:
                        for result in probe.auto_focus(processes):
                            self.input_event('focus_request',source='automatic_start',**result)
                    except (OSError,ValueError) as error:self.input_event('focus_request_failed',source='automatic_start',error=str(error))
                if overlay:overlay.pump()
                current=probe.sample(processes,self.input_trace)
                if overlay:overlay.update(current if current.get('focused') else None)
                if hasattr(probe,'window_diagnostics') and time.monotonic()>=next_windows:
                    next_windows=time.monotonic()+1
                    visible={}
                    for window in probe.window_diagnostics(processes,known_windows):
                        key=(window['window'],window['pid'],window['start_ticks'])
                        visible[key]=window
                        if key not in known_windows:self.input_event('owned_window_opened',**window)
                    for key,window in known_windows.items():
                        if key not in visible:self.input_event('owned_window_closed',window=window['window'],pid=window['pid'],start_ticks=window['start_ticks'])
                    known_windows=visible
                if current!=previous:
                    row=self.input_event('input_state',**current)
                    if previous and previous.get('focused') and not current.get('focused'):
                        self.input_event('focus_lost',movement_keys_down_before=previous.get('movement_keys_down',0))
                    old_game=previous and previous.get('focused') and previous.get('role')=='game'
                    new_game=current.get('focused') and current.get('role')=='game'
                    if old_game and (not new_game or current.get('window')!=previous.get('window')):
                        self.input_event('game_focus_lost',window=previous.get('window'),pid=previous.get('pid'),
                                         to_role=current.get('role','outside'),movement_keys_down_before=previous.get('movement_keys_down',0))
                    if new_game and (not old_game or current.get('window')!=previous.get('window')):
                        self.input_event('game_focus_gained',window=current.get('window'),pid=current.get('pid'))
                    if self.focus_callback and current.get('focused') and current.get('role')=='game':
                        self.focus_callback(row)
                    previous=current
                self.done.wait(.1)
        except Exception as error:
            # A diagnostic failure must never prevent the game or the normal log monitor from running.
            self.input_available=False;self.input_error=type(error).__name__+': '+str(error)
            with self.lock:
                self.metadata['input_logging'].update(available=False,error=self.input_error)
                self.metadata['overlay']['available']=False
                self._metadata()
            self.input_event('input_monitor_unavailable',error=self.input_error)
        finally:
            if overlay:
                if not overlay.dismissed:self.overlay_anchor=overlay.anchor
                overlay.close()
            if probe:probe.close()

    def snapshot_network(self, processes):
        from ge_wine_network import connections
        current,errors = connections(processes)
        with self.lock:
            def write(event, row):
                payload = json.dumps(dict(time=timestamp(),event=event,**row),ensure_ascii=False)+'\n'
                if self.index.record('network.jsonl',payload.encode(),self.lines['network.jsonl']+1,structured=True):
                    self.streams['network.jsonl'].write(payload)
                    self.lines['network.jsonl'] += 1
            for key,row in current.items():
                if key not in self.network_known:write('connection_observed',row)
                elif row != self.network_known[key]:write('connection_changed',row)
            for key,row in self.network_known.items():
                if key not in current:write('connection_no_longer_observed',row)
            for error in errors:write('network_coverage_error',dict(error=error))
            self.network_known=current

    def publish_repetitions(self, scan_native=True):
        backlog,errors = self.live_reader.scan((self.path/'calls').rglob('*.log'),max_seconds=.5 if self.full_trace else 2) if scan_native else ([],[])
        for entry in errors:
            self.event('native_log_scan_error',**entry)
        with self.lock:
            for name,output in self.streams.items():
                output.flush()
                self.index.checkpoint(name)
            native_files = list(self.live_reader.positions)
            summary = self.index.export(native_files,live_files=native_files)
            summary.update(state='running',updated_at=timestamp(),interval_seconds=REPETITIONS_INTERVAL,
                           live_indexing_pending=backlog,live_indexing_errors=errors)
            self.metadata['deduplication'] = summary
            self._metadata()
            return summary

    def start(self):
        self.snapshot()
        self.input_thread=threading.Thread(target=self.monitor_input,daemon=True)
        self.input_thread.start()
        def monitor():
            while not self.done.wait(.25):
                try:
                    self.snapshot()
                    current = self.clock()
                    if current>=self.api_flush_at:
                        with self.lock:self.streams['api-console.log'].flush()
                        self.api_flush_at=current+1
                    if current >= self.next_repetitions_export:
                        self.publish_repetitions()
                        # Keep the cadence without a burst of catch-up exports after a slow scan.
                        self.next_repetitions_export += ((self.clock()-self.next_repetitions_export)//REPETITIONS_INTERVAL+1)*REPETITIONS_INTERVAL
                except OSError as error:
                    self.event('monitor_error', error=str(error))
        self.thread = threading.Thread(target=monitor, daemon=True)
        self.thread.start()

    def close(self, result=None, error=None):
        if self.closed:
            return self.metadata.get('deduplication', {})
        self.done.set()
        if self.thread:
            self.thread.join()
        if self.input_thread:
            self.input_thread.join()
        try:
            self.snapshot()
            self.event('recording_end', exit_code=result, error=error,
                       still_observed=[row['pid'] for row in self.known.values()])
            self.metadata.update(ended=timestamp(),exit_code=result,error=error,
                                 still_observed=list(self.known.values()))
            if self.overlay_anchor and (self.overlay_anchor['target'].get('role')=='game' or result or error):
                self.metadata['overlay']['recovery_seconds']=120
                self.metadata['overlay']['last_anchor']=self.overlay_anchor
            self._metadata()
            for name, output in self.streams.items():
                output.flush()
                self.index.checkpoint(name)
            pending = compact_files(self.index, (self.path/'calls').rglob('*.log'))
            backlog,errors = self.live_reader.scan([self.path/file for file in pending]) if pending else ([],[])
            summary = self.index.export(pending,live_files=pending)
            summary.update(state='finished',updated_at=timestamp(),interval_seconds=REPETITIONS_INTERVAL,
                           live_indexing_pending=backlog,live_indexing_errors=errors)
            self.metadata.update(ended=timestamp(), exit_code=result, error=error,
                                 still_observed=list(self.known.values()), deduplication=summary)
            self._metadata()
            return summary
        except OSError as processing_error:
            self.metadata['log_processing_error'] = str(processing_error)
            self._metadata()
            raise
        finally:
            self.closed = True
            for output in self.streams.values():
                output.close()
            self.index.close()
            self.prune_logs()
            if self.metadata['overlay'].get('recovery_seconds'):
                try:
                    from ge_wine_overlay import spawn_recovery
                    self.recovery_process=spawn_recovery(self.path,self.overlay_anchor,self.input_environment)
                except OSError as spawn_error:
                    self.metadata['overlay']['recovery_error']=str(spawn_error)
                    self._metadata()
