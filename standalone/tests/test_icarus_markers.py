import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ge_wine_icarus import native_shader_override,check_prefix,VC_VERBS
from ge_wine_logging import RunLog
from ge_wine_markers import append_closed_marker
from ge_wine_export import export_recording
import test_launcher


class IcarusMarkersTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name)

    def test_native_override_replaces_only_compiler_43_and_retains_other_dll_settings(self):
        env=dict(WINEDLLOVERRIDES='d3d9=b;D3DCOMPILER_43.dll,d3dcompiler_47=b;mscoree=')
        native_shader_override(env)
        self.assertEqual(env['WINEDLLOVERRIDES'],'d3d9=b;d3dcompiler_47=b;mscoree=;d3dcompiler_43=n,b')
        native_shader_override(env)
        self.assertEqual(env['WINEDLLOVERRIDES'].count('d3dcompiler_43='),1)

    def test_prefix_health_checks_real_pe_headers_in_both_architectures_and_nested_layout(self):
        layout=self.root/'pfx'
        for directory,machine in (('system32',0x8664),('syswow64',0x14c)):
            path=layout/'drive_c/windows'/directory/'d3dcompiler_43.dll';path.parent.mkdir(parents=True)
            data=bytearray(160);data[:2]=b'MZ';struct.pack_into('<I',data,60,128)
            data[128:132]=b'PE\0\0';struct.pack_into('<H',data,132,machine);path.write_bytes(data)
        (layout/'winetricks.log').write_text('\n'.join(VC_VERBS))
        self.assertTrue(check_prefix(self.root)['ready'])
        path=layout/'drive_c/windows/system32/d3dcompiler_43.dll'
        data=bytearray(path.read_bytes());data[65:81]=b'Wine builtin DLL';path.write_bytes(data)
        health=check_prefix(self.root)
        self.assertFalse(health['ready']);self.assertFalse(health['shader_compilers']['system32']['native'])
        self.assertTrue(health['shader_compilers']['syswow64']['native'])

    def test_read_only_health_action_does_not_initialize_missing_prefix_or_launch_backend(self):
        fixture=test_launcher.LauncherTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        prefix=fixture.root/'not-created'
        result=fixture.run_cli('--check-icarus',prefix)
        self.assertEqual(result.returncode,1,result.stderr)
        self.assertFalse(json.loads(result.stdout)['ready'])
        self.assertFalse(prefix.exists())

    def test_icarus_launch_applies_native_compiler_policy_after_confirmed_setup(self):
        fixture=test_launcher.LauncherTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        with patch.dict(os.environ,WINEDLLOVERRIDES='d3dcompiler_43=b;d3d9=b'):
            result=fixture.run_cli('--profile','icarus-online',fixture.exe)
        self.assertEqual(result.returncode,0,result.stderr)
        graphics=json.loads(result.stdout)['graphics']
        self.assertEqual(graphics['WINEDLLOVERRIDES'],'d3d9=b;d3dcompiler_43=n,b')

    def test_post_session_markers_keep_live_log_unchanged_and_are_exported(self):
        log=RunLog(dict(WINEPREFIX=str(self.root)),['Game.exe'],str(self.root),'standard','d'*32)
        self.addCleanup(log.close)
        log.mark('working')
        with self.assertRaises(ValueError):append_closed_marker(log.path,'input-bug')
        log.close(1)
        original=(log.path/'input.jsonl').read_bytes()
        for kind in ('gameguard-2','input-bug','gameguard-2'):append_closed_marker(log.path,kind)
        rows=[json.loads(line) for line in (log.path/'postmortem.jsonl').read_text().splitlines()]
        self.assertEqual([row['sequence'] for row in rows],[1,2,3])
        self.assertTrue(all(row['after_session_end'] for row in rows))
        self.assertEqual((log.path/'input.jsonl').read_bytes(),original)
        self.assertEqual(json.loads((log.path/'session.json').read_text())['post_session_markers'],3)
        archive=Path(export_recording(log.path,self.root/'archive.zip'))
        with zipfile.ZipFile(archive) as output:
            self.assertEqual(output.read(log.path.name+'/postmortem.jsonl'),(log.path/'postmortem.jsonl').read_bytes())

    def test_post_session_marker_rejects_symlink_output(self):
        log=RunLog(dict(WINEPREFIX=str(self.root)),['Game.exe'],str(self.root),'standard','e'*32)
        self.addCleanup(log.close);log.close()
        target=self.root/'do-not-change';target.write_text('original')
        (log.path/'postmortem.jsonl').symlink_to(target)
        with self.assertRaises(OSError):append_closed_marker(log.path,'gameguard-2')
        self.assertEqual(target.read_text(),'original')


if __name__=='__main__':unittest.main()
