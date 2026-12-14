import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from install_guard import install, FILES, UNIT


class GuardInstallTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)/'root'
        self.payload = self.root/'usr/share/ge-wine/guard'
        self.payload.mkdir(parents=True)
        for name in FILES:
            shutil.copyfile(Path(__file__).resolve().parents[1]/name, self.payload/name)

    def test_retained_runtime_and_uninstaller_work_without_frontend_or_payload(self):
        base = install(self.payload, self.root)
        unit = self.root/UNIT.relative_to('/')
        self.assertIn('ExecStart=/var/lib/ge-wine-guard/ge-wine-guard', unit.read_text())
        shutil.rmtree(self.root/'usr')
        env = dict(os.environ, XDG_STATE_HOME=str(self.root/'state'))
        env.pop('PYTHONPATH', None)
        result = subprocess.run([sys.executable, str(base/'runtime/ge_wine_guard.py'), '--help'],
                                cwd=self.root, env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run(['/bin/sh', str(base/'uninstall'), '--help'],
                                cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(unit.is_file())
        for name in ('ge-wine-guard', 'guard-maintainer.sh', 'uninstall'):
            self.assertEqual((base/name).stat().st_mode & 0o777, 0o755)

    def test_upgrade_refreshes_payload_without_deleting_unrelated_local_data(self):
        base = install(self.payload, self.root)
        (base/'local-note').write_text('keep')
        path = self.payload/'ge_wine_guard.py'
        path.write_text(path.read_text()+'\n# Updated guard payload\n')
        install(self.payload, self.root)
        self.assertIn('Updated guard payload', (base/'runtime/ge_wine_guard.py').read_text())
        self.assertEqual((base/'local-note').read_text(), 'keep')
        self.assertEqual((base/'runtime/ge_wine_guard.py').stat().st_mode & 0o777, 0o644)

    def test_directory_links_are_rejected_without_writing_outside_the_target(self):
        target = self.root/'var/lib/ge-wine-guard'
        target.parent.mkdir(parents=True)
        outside = self.root/'outside'; outside.mkdir()
        target.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symbolischer Link'):
            install(self.payload, self.root)
        self.assertEqual(list(outside.iterdir()), [])

    def test_missing_payload_fails_before_existing_installation_is_modified(self):
        base = install(self.payload, self.root)
        prior = (base/'runtime/ge_wine_guard.py').read_bytes()
        (self.payload/'ge_wine_guard.py').write_text('new content')
        (self.payload/'ge_wine_control.py').unlink()
        with self.assertRaises(ValueError):
            install(self.payload, self.root)
        self.assertEqual((base/'runtime/ge_wine_guard.py').read_bytes(), prior)


if __name__ == '__main__':
    unittest.main()
