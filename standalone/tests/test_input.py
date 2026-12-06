import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ge_wine_input import FocusProbe,process_role
from ge_wine_logging import RunLog
from ge_wine_export import export_recording
from ge_wine_sessions import identity
from ge_wine_dedup import canonical


class InputRecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)

    def log(self,**options):
        environment={'WINEPREFIX':str(self.root/'prefix')}
        log=RunLog(environment,['test'],str(self.root),'standard','e'*32,**options)
        self.addCleanup(log.close)
        return log,environment

    def test_input_trace_is_explicit_and_markers_retain_real_repeats(self):
        log,environment=self.log()
        self.assertNotIn('+keyboard',environment['WINEDEBUG'])
        self.assertEqual(environment['UMU_LOG'],'info')
        log.mark('input-bug');log.mark('working');log.mark('input-bug')
        rows=[json.loads(line) for line in (log.path/'input.jsonl').read_text().splitlines()]
        self.assertEqual([r['kind'] for r in rows],['input-bug','working','input-bug'])
        self.assertEqual([r['sequence'] for r in rows],[1,2,3])
        with self.assertRaises(ValueError):log.mark('anything')
        log.close()
        with self.assertRaises(ValueError):log.mark('working')
        detailed,env=self.log(input_trace=True)
        self.assertIn('+dinput,+event,+keyboard,+x11drv',env['WINEDEBUG'])

    def test_window_roles_separate_actual_icarus_client_from_launchers_and_guard(self):
        self.assertEqual(process_role(dict(command=['C:\\VFUN\\Icarus_Online\\bin32\\launcher.exe'])),'game')
        self.assertEqual(process_role(dict(command=['VFUNLauncher.exe'])),'launcher')
        self.assertEqual(process_role(dict(command=['IcarusLauncher.exe'])),'launcher')
        self.assertEqual(process_role(dict(command=['GameMon.des'])),'helper')
        self.assertEqual(process_role(dict(command=['VLauncher.exe','--type=renderer'])),'helper')

    def test_keyboard_timeline_survives_content_deduplication(self):
        first=b'1.000:0010:0020:trace:keyboard:key_up W'
        next_event=b'2.000:0010:0020:trace:keyboard:key_up W'
        self.assertNotEqual(canonical(first)[0],canonical(next_event)[0])
        self.assertEqual(canonical(first)[0],canonical(first)[0])
        self.assertEqual(canonical(b'1.00:0010:0020:trace:module:repeat')[0],canonical(b'2.00:0030:0040:trace:module:repeat')[0])

    @unittest.skipUnless(sys.platform=='linux','X11 monitor is Linux-only')
    def test_monitor_auto_focus_default_and_opt_out(self):
        import threading
        for enabled in (True,False):
            log,_=self.log(**({} if enabled else dict(auto_focus=False)))
            sampled=threading.Event();calls=[]
            class Probe:
                def __init__(self,env):pass
                def auto_focus(self,processes):
                    calls.append(True)
                    return [dict(pid=42,window=7,result='requested')]
                def sample(self,processes,detailed=False):
                    sampled.set();return dict(focused=False)
                def close(self):pass
            with patch('ge_wine_input.FocusProbe',Probe),patch.object(log,'snapshot'):
                log.start();self.assertTrue(sampled.wait(2));log.close()
            self.assertEqual(bool(calls),enabled)
            rows=[json.loads(line) for line in (log.path/'input.jsonl').read_text().splitlines()]
            self.assertEqual(any(row.get('source')=='automatic_start' for row in rows),enabled)

    @unittest.skipUnless(sys.platform=='linux','X11 monitor is Linux-only')
    def test_monitor_records_focus_loss_without_synthetic_input(self):
        log,_=self.log()
        class Probe:
            step=0
            def __init__(self,environment):pass
            def sample(self,processes,detailed=False):
                self.step+=1
                if self.step in (1,3):return dict(focused=False)
                return dict(focused=True,pid=os.getpid(),window=123,movement_keys_down=1)
            def auto_focus(self,processes):return []
            def close(self):pass
        with patch('ge_wine_input.FocusProbe',Probe),patch.object(log,'snapshot'):
            log.start()
            deadline=time.monotonic()+3
            while log.input_sequence<6 and time.monotonic()<deadline:time.sleep(.02)
            log.close()
        rows=[json.loads(line) for line in (log.path/'input.jsonl').read_text().splitlines()]
        self.assertTrue(any(r['event']=='focus_lost' and r['movement_keys_down_before']==1 for r in rows))
        self.assertEqual(len([r for r in rows if r['event']=='input_state' and not r['focused']]),2)

    def test_cli_exports_a_running_recording_without_launching_a_backend(self):
        import subprocess
        log,_=self.log()
        result=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'ge_wine.py'),
                               '--export-logs',str(log.path),'--output',str(self.root/'cli.zip')],
                              capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue((self.root/'cli.zip').is_file())
        self.assertIn(str(self.root/'cli.zip'),result.stdout)

    def test_export_live_database_is_consistent_and_does_not_include_symlinks(self):
        log,_=self.log()
        log.console('stdout','repeated\n'*50);log.publish_repetitions()
        private=self.root/'outside.log';private.write_text('not part of recording')
        (log.path/'foreign.log').symlink_to(private)
        output=self.root/'capture.zip'
        self.assertEqual(export_recording(log.path,output),str(output))
        self.assertEqual(output.stat().st_mode & 0o777,0o600)
        with zipfile.ZipFile(output) as archive:
            self.assertNotIn(log.path.name+'/foreign.log',archive.namelist())
            manifest=json.loads(archive.read(log.path.name+'/export.json'))
            self.assertIn('SQLite online backup',manifest['database'])
            db=self.root/'backup.sqlite3';db.write_bytes(archive.read(log.path.name+'/dedup.sqlite3'))
        connection=sqlite3.connect(db)
        self.addCleanup(connection.close)
        self.assertEqual(connection.execute('pragma quick_check').fetchone(),('ok',))
        self.assertEqual(connection.execute("select count from messages where file='console.log'").fetchone(),(50,))
        log.console('stdout','still running\n')
        with self.assertRaises(ValueError):export_recording(log.path,log.path/'recursive.zip')


@unittest.skipUnless(sys.platform=='linux' and os.environ.get('DISPLAY'),'Requires Linux X display')
class NativeFocusTests(unittest.TestCase):
    def setUp(self):
        try:from Xlib import display,X
        except ImportError:self.skipTest('python-xlib is installed by Linux CI')
        self.X=X;self.display=display.Display();self.addCleanup(self.display.close)
        self.root=self.display.screen().root
        self.own=self.root.create_window(0,0,200,100,0,self.display.screen().root_depth)
        self.foreign=self.root.create_window(230,0,100,100,0,self.display.screen().root_depth)
        pid_atom=self.display.intern_atom('_NET_WM_PID')
        self.own.change_property(pid_atom,self.display.intern_atom('CARDINAL'),32,[os.getpid()])
        self.foreign.change_property(pid_atom,self.display.intern_atom('CARDINAL'),32,[99999999])
        self.own.map();self.foreign.map();self.display.sync()
        self.addCleanup(self.own.destroy);self.addCleanup(self.foreign.destroy)
        self.probe=FocusProbe(os.environ);self.addCleanup(self.probe.close)
        self.processes={(os.getpid(),identity(os.getpid())):{'name':'test'}}

    def test_focus_sampling_scopes_keys_to_owned_window(self):
        from Xlib import XK
        from Xlib.ext import xtest
        self.own.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        key=self.display.keysym_to_keycode(XK.string_to_keysym('w'))
        xtest.fake_input(self.display,self.X.KeyPress,key);self.display.sync()
        try:
            sample=self.probe.sample(self.processes)
            self.assertTrue(sample['focused']);self.assertEqual(sample['movement_keys_down'],1)
            self.assertNotIn('movement_keys',sample)
            self.assertIn('w',self.probe.sample(self.processes,True)['movement_keys'])
            self.foreign.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
            self.assertEqual(self.probe.sample(self.processes,True),{'focused':False})
        finally:
            xtest.fake_input(self.display,self.X.KeyRelease,key);self.display.sync()

    def test_auto_focus_handover_is_quiet_once_and_excludes_helpers(self):
        self.foreign.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        key=next(iter(self.processes))
        game=dict(association='session',command=['C:\\game\\Game.exe'])
        self.assertEqual(self.probe.auto_focus({key:dict(game,association='shared-prefix')}),[])
        self.assertEqual(self.probe.auto_focus({key:dict(game,command=['VLauncher.exe'])}),[])
        with patch.object(self.probe,'foreground_pid',return_value=os.getpid()), \
             patch.object(self.probe,'active_window_id',return_value=self.probe.initial_active):
            with patch('ge_wine_input.time.monotonic',return_value=10):self.assertEqual(self.probe.auto_focus({key:game}),[])
            with patch('ge_wine_input.time.monotonic',return_value=10.4):requests=self.probe.auto_focus({key:game})
        self.assertEqual(requests[0]['result'],'requested')
        self.assertEqual(requests[0]['window'],self.own.id)
        self.assertEqual(self.probe.auto_focus({key:game}),[])
        self.assertEqual(self.probe.sample(self.processes),dict(focused=False))

    def test_auto_focus_never_activates_helpers_over_already_focused_game(self):
        self.own.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        key=next(iter(self.processes))
        rows={key:dict(association='session',command=['Game.exe'])}
        with patch.object(self.probe,'activate',side_effect=AssertionError('Must not reactivate')):
            self.assertEqual(self.probe.auto_focus(rows)[0]['result'],'already_focused')
            self.assertEqual(self.probe.auto_focus(rows),[])

    def test_auto_focus_does_not_move_held_keyboard_input_or_steal_foreign_focus(self):
        from Xlib import XK
        from Xlib.ext import xtest
        self.foreign.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        key=next(iter(self.processes));rows={key:dict(association='session',command=['Game.exe'])}
        code=self.display.keysym_to_keycode(XK.string_to_keysym('w'))
        xtest.fake_input(self.display,self.X.KeyPress,code);self.display.sync()
        try:
            with patch.object(self.probe,'activate',side_effect=AssertionError('Must not activate')):
                self.assertEqual(self.probe.auto_focus(rows),[])
        finally:xtest.fake_input(self.display,self.X.KeyRelease,code);self.display.sync()
        with patch('ge_wine_input.time.monotonic',return_value=20):self.probe.auto_focus(rows)
        with patch('ge_wine_input.time.monotonic',return_value=20.4):
            self.assertEqual(self.probe.auto_focus(rows)[0]['result'],'skipped')

    def test_activation_requests_only_owned_visible_windows_and_rejects_stale_pid(self):
        self.foreign.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        result=self.probe.activate(self.processes)
        self.assertEqual(result['window'],self.own.id)
        self.assertEqual(result['result'],'requested')
        with self.assertRaises(ValueError):self.probe.activate({(os.getpid(),'stale'):{}})
