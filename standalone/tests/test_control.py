import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ge_wine_control as control
import ge_wine_guard as guard
import test_launcher


class Response(io.BytesIO):
    status = 200

    def geturl(self):
        return control.CONTROL_URL


class ControlTests(unittest.TestCase):
    def test_https_request_uses_fixed_endpoint_no_cache_and_bounded_timeout(self):
        with patch.object(control, 'urlopen', return_value=Response(b'{"schema":1,"disabled":0}')) as fetch:
            self.assertEqual(control.fetch_switch(), 0)
        request = fetch.call_args.args[0]
        self.assertTrue(request.full_url.startswith(control.CONTROL_URL + '?check='))
        self.assertIn('no-cache', request.get_header('Cache-control'))
        self.assertEqual(fetch.call_args.kwargs['timeout'], 3)

    def test_enabled_and_invalid_remote_documents_fail_closed(self):
        for value in (b'{}', b'[]', b'{"schema":1,"disabled":false}',
                      b'{"schema":1,"disabled":"0"}', b'{"schema":1,"disabled":2}',
                      b'{"schema":2,"disabled":0}', b'<html>proxy-password</html>', b'x' * 4097):
            with self.subTest(value=value[:60]), patch.object(control, 'urlopen', return_value=Response(value)):
                with self.assertRaises(control.ReleaseBlocked) as error:
                    control.fetch_switch()
                self.assertNotIn('proxy-password', str(error.exception))
        with patch.object(control, 'urlopen', side_effect=OSError('private proxy credentials')):
            with self.assertRaises(control.ReleaseBlocked) as error:
                control.fetch_switch()
            self.assertNotIn('credentials', str(error.exception))
        with patch.object(control, 'urlopen', return_value=Response(b'{"schema":1,"disabled":1}')):
            self.assertEqual(control.fetch_switch(), 1)

    def test_cli_block_prevents_any_backend_or_prerequisite_launch(self):
        fixture = test_launcher.LauncherTests()
        fixture.setUp(); self.addCleanup(fixture.doCleanups)
        calls = fixture.root / 'calls'
        with patch.dict(os.environ, GE_WINE_FIXTURE_SWITCH='1', TEST_CALL_LOG=str(calls)):
            result = fixture.run_cli('--profile', 'icarus-phoenix', fixture.exe)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('disabled=1', result.stderr)
        self.assertFalse(calls.exists())

    def test_running_session_is_stopped_on_next_poll_even_if_previous_check_allowed(self):
        from ge_wine_sessions import Session
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, XDG_STATE_HOME=temporary):
            session = Session(); self.addCleanup(session.close)
            messages = []
            with patch.object(control, 'fetch_switch', side_effect=[0, 1]), patch.object(control, 'INTERVAL', .1):
                with self.assertRaisesRegex(control.ReleaseBlocked, 'disabled=1'):
                    with control.ReleaseGate(session, messages.append):
                        session.run([sys.executable, '-c', 'import time;time.sleep(60)'], dict(os.environ), temporary)
            self.assertTrue(session.cancelled.is_set())
            self.assertTrue(any('disabled=1' in message for message in messages))

    def test_guard_polls_on_ten_second_cadence_and_stays_blocked_on_network_failure(self):
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, XDG_STATE_HOME=temporary):
            service = guard.Guard()
            with patch.object(guard, 'fetch_switch', side_effect=[0, 1, control.ReleaseBlocked('offline')]) as fetch, \
                    patch.object(guard, 'stop_all', return_value=0) as stop:
                for stamp, expected_calls, blocked in ((0,1,False),(9.99,1,False),(10,2,True),(19.9,2,True),(20,3,True)):
                    with patch.object(guard.time, 'monotonic', return_value=stamp):
                        service.step()
                    self.assertEqual(fetch.call_count, expected_calls)
                    self.assertEqual(service.blocked, blocked)
                self.assertEqual(stop.call_count, 3)
                self.assertIn('offline', guard.state_path().read_text())

    @unittest.skipUnless(sys.platform == 'linux', 'Independent service tracks Linux processes')
    def test_separate_guard_stops_legacy_sessions_and_later_restarts_but_preserves_unrelated_process(self):
        from ge_wine_sessions import identity
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            env = dict(os.environ, XDG_STATE_HOME=str(root), PYTHONPATH=str(Path(control.__file__).parent))
            legacy_code = ('import os,sys;from ge_wine_sessions import Session; '
                           's=Session();s.run([sys.executable,"-c","import time;time.sleep(60)"],dict(os.environ),os.getcwd())')
            service_code = ('from unittest.mock import patch;import ge_wine_guard; '
                            'p=patch("ge_wine_guard.fetch_switch",return_value=1);p.start();ge_wine_guard.main([])')
            processes = []
            try:
                unrelated = subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])
                processes.append(unrelated)
                legacy = subprocess.Popen([sys.executable,'-c',legacy_code], env=env)
                processes.append(legacy)
                end = time.monotonic() + 5
                child = None
                while time.monotonic() < end:
                    for path in (root/'ge-wine/sessions').glob('*.json'):
                        data = json.loads(path.read_text())
                        if data.get('children'):
                            child = int(next(iter(data['children']))); break
                    if child: break
                    time.sleep(.02)
                self.assertIsNotNone(child)
                service = subprocess.Popen([sys.executable,'-c',service_code], env=env,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                processes.append(service)
                self.assertEqual(legacy.wait(timeout=6), -15)
                self.assertIsNone(identity(child))
                again = subprocess.Popen([sys.executable,'-c',legacy_code], env=env)
                processes.append(again)
                self.assertEqual(again.wait(timeout=6), -15)
                self.assertIsNone(unrelated.poll())
                service.terminate(); service.wait(timeout=6)
                self.assertFalse(json.loads((root/'ge-wine/guard.json').read_text())['active'])
            finally:
                for process in reversed(processes):
                    if process.poll() is None: process.kill()
                    process.wait(timeout=6)


if __name__ == '__main__':
    unittest.main()
