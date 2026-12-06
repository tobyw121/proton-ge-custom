import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ge_wine_retention import prune_recordings
from ge_wine_logging import RunLog
from ge_wine_dedup import LogIndex,is_api_trace


class RetentionApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.prefix=Path(self.temp.name);self.base=self.prefix/'logs';self.base.mkdir()

    def folder(self,i,finished=True):
        token=f'{i:08x}'+'a'*24
        path=self.base/f'2026-12-06_10-{i:02d}-00_000000_{token[:8]}'
        path.mkdir();(path/'.dedup.lock').touch()
        meta=dict(schema=1,session=token,ended=f'2026-12-06T10:{i:02d}:00+01:00' if finished else None,
                  deduplication=dict(state='finished' if finished else 'running'))
        (path/'session.json').write_text(json.dumps(meta));(path/'console.log').write_text('recorded')
        return path

    def test_only_five_completed_recordings_remain_and_unknown_or_running_are_retained(self):
        old=[self.folder(i) for i in range(8)]
        malformed=self.folder(10);(malformed/'session.json').write_text('[]')
        active=self.folder(9,False);unknown=self.base/'my-notes';unknown.mkdir()
        (self.base/'foreign-link').symlink_to(self.prefix,target_is_directory=True)
        result=prune_recordings(self.base)
        self.assertEqual(len(result['removed']),3)
        self.assertTrue(all(not p.exists() for p in old[:3]))
        self.assertTrue(all(p.exists() for p in old[3:]))
        self.assertTrue(active.exists());self.assertTrue(unknown.exists());self.assertTrue(malformed.exists())

    def test_locked_completed_folder_and_open_native_writer_are_never_deleted(self):
        paths=[self.folder(i) for i in range(8)]
        index=LogIndex(paths[0]);self.addCleanup(index.close)
        with (paths[1]/'native.log').open('w') as writer:
            writer.write('still running');writer.flush()
            result=prune_recordings(self.base)
        self.assertTrue(paths[0].exists());self.assertTrue(paths[1].exists())
        self.assertFalse(paths[2].exists())
        self.assertEqual(len(result['protected']),2)

    def test_cleanup_is_automatic_after_recording_close(self):
        for i in range(7):self.folder(i)
        log=RunLog(dict(WINEPREFIX=str(self.prefix)),['test'],str(self.prefix),'standard','d'*32)
        self.addCleanup(log.close)
        self.assertEqual(len([p for p in self.base.iterdir() if p.is_dir()]),6)
        log.close()
        self.assertEqual(len([p for p in self.base.iterdir() if p.is_dir()]),5)
        self.assertTrue(log.path.exists())

    def test_api_capture_keeps_every_call_without_per_call_sqlite_rows_or_gui_spam(self):
        log=RunLog(dict(WINEPREFIX=str(self.prefix)),['test'],str(self.prefix),'standard','f'*32,full_trace=True)
        self.addCleanup(log.close)
        line='1.000:0020:0030:Call kernel32.GetTickCount() ret=12345678\n'
        self.assertTrue(is_api_trace(line.encode()))
        self.assertTrue(is_api_trace(b'1.1:0020:0030:trace:relay:call API'))
        self.assertFalse(is_api_trace(b'application text Call kernel32.NotATrace()'))
        with patch.object(log,'clock',return_value=0):
            visible=[log.console('stderr',line) for _ in range(5000)]
        log.console('stderr','real error remains visible\n')
        log.close()
        data=(log.path/'api-console.log').read_text()
        self.assertEqual(data.count(line),5000)
        self.assertLessEqual(sum(bool(line) for line in visible),8)
        self.assertIn('real error remains visible',(log.path/'console.log').read_text())
        import sqlite3
        db=sqlite3.connect(log.path/'dedup.sqlite3');self.addCleanup(db.close)
        self.assertEqual(db.execute("select lines from raw_traces where file='api-console.log'").fetchone(),(5000,))
        self.assertEqual(db.execute("select count(*) from messages where file='api-console.log'").fetchone(),(0,))

    def test_native_api_call_ret_timeline_is_not_deduplicated(self):
        log=RunLog(dict(WINEPREFIX=str(self.prefix)),['test'],str(self.prefix),'standard','c'*32)
        self.addCleanup(log.close)
        path=Path(log.invocation({}))/'steam-default.log'
        data=b'1.000:0020:0030:Call kernel32.Test() ret=1234\n'*100+b'1.001:0020:0030:Ret  kernel32.Test() retval=1\n'*100
        path.write_bytes(data)
        log.publish_repetitions();log.publish_repetitions()
        self.assertEqual(log.index.raw_counts['calls/0001/steam-default.log'],200)
        log.close()
        self.assertEqual(path.read_bytes(),data)
