import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import test_launcher
from ge_speed import SpeedSession, SpeedControl, validate_factor, attach_speed, attachment_record, debugger_summary, debugger_failure
from ge_wine_sessions import identity

PROBE = r'''
#define _GNU_SOURCE
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include <sys/prctl.h>
static long long ns(clockid_t clock) {
 struct timespec ts; if(clock_gettime(clock,&ts)) return -1;
 return (long long)ts.tv_sec*1000000000LL+ts.tv_nsec;
}
int main(void) {
 prctl(PR_SET_PTRACER,(unsigned long)getppid(),0,0,0);
 char command[20];
 printf("%ld\n",(long)getpid()); fflush(stdout);
 while(fgets(command,sizeof(command),stdin)) {
  if(command[0]=='e') { execl("/proc/self/exe","probe",(char*)0); return 2; }
  long long boot=ns(CLOCK_BOOTTIME), mono=ns(CLOCK_MONOTONIC), raw=ns(CLOCK_MONOTONIC_RAW), wall=ns(CLOCK_REALTIME);
  struct timespec delay={0,150000000}; nanosleep(&delay,0);
  printf("{\"mono\":%lld,\"raw\":%lld,\"wall\":%lld,\"boot\":%lld,\"start\":%lld,\"end\":%lld}\n",
   ns(CLOCK_MONOTONIC)-mono,ns(CLOCK_MONOTONIC_RAW)-raw,ns(CLOCK_REALTIME)-wall,ns(CLOCK_BOOTTIME)-boot,mono,ns(CLOCK_MONOTONIC));
  fflush(stdout);
 }
 return 0;
}
'''


@unittest.skipUnless(shutil.which('gcc'), 'Requires GCC')
class SpeedTests(unittest.TestCase):
    def tearDown(self):
        # Tcl interpreters from closed test windows must be collected on the UI thread.
        import gc
        gc.collect()

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temporary.name)
        cls.addClassCleanup(cls.temporary.cleanup)
        (cls.root/'probe.c').write_text(PROBE)
        source = Path(__file__).resolve().parents[1]/'speed/ge_speed.c'
        cls.architectures = []
        for architecture in ('64','32'):
            directory = cls.root / ('lib'+architecture)
            directory.mkdir()
            result = subprocess.run(['gcc','-m'+architecture,'-std=gnu11','-Wall','-Wextra','-Werror','-O2','-shared','-fPIC',
                                     str(source),str(source.with_name('ge_attach.c')),'-ldl','-pthread','-o',str(directory/'libge_speed.so')],capture_output=True,text=True)
            if result.returncode:
                if architecture == '64':
                    raise RuntimeError(result.stderr)
                continue
            subprocess.run(['gcc','-m'+architecture,'-O2',str(cls.root/'probe.c'),'-o',str(cls.root/('probe'+architecture))], check=True, capture_output=True)
            if architecture == '32':
                subprocess.run(['gcc','-m32','-O2','-D_TIME_BITS=64','-D_FILE_OFFSET_BITS=64',str(cls.root/'probe.c'),'-o',str(cls.root/'probe32time64')], check=True, capture_output=True)
            cls.architectures.append(architecture)

    def spawn(self, architecture, extra_environment=None):
        env = dict(os.environ, **(extra_environment or {}))
        session = SpeedSession(env, self.root)
        self.addCleanup(session.close)
        process = subprocess.Popen([str(self.root/('probe'+architecture))], env=env, stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        def finish():
            if process.poll() is None:
                process.stdin.close(); process.wait(timeout=5)
            process.stdout.close(); process.stderr.close()
        self.addCleanup(finish)
        self.assertEqual(int(process.stdout.readline()), process.pid)
        return process, SpeedControl(process.pid), session

    def measure(self, process, expected):
        process.stdin.write('sample\n'); process.stdin.flush()
        sample = json.loads(process.stdout.readline())
        for clock in ('mono','raw'):
            self.assertAlmostEqual(sample[clock]/sample['boot'], expected, delta=.15*max(1,expected))
        self.assertAlmostEqual(sample['wall']/sample['boot'], 1, delta=.15)
        self.assertGreaterEqual(sample['end'], sample['start'])
        return sample

    def check_scaling(self, architecture):
        process, control, session = self.spawn(architecture)
        previous = self.measure(process, 1)
        for factor in (2, .5, 1):
            control.set(factor)
            sample = self.measure(process, factor)
            self.assertGreaterEqual(sample['start'], previous['end'])
            # Changing factor must preserve the accumulated clock, not multiply uptime.
            self.assertLess(sample['start']-previous['end'], 5_000_000_000)
            state = control.read()
            self.assertFalse(state['pending'])
            self.assertEqual(state['applied'], factor)
            self.assertGreater(state['calls'], 0)
            previous = sample
        commands = [json.loads(line)['factor'] for line in (session.path/'commands.jsonl').read_text().splitlines()]
        self.assertEqual(commands,[2,.5,1])

    def test_64bit_clocks_slow_down_speed_up_and_reset_continuously(self):
        self.check_scaling('64')

    def test_32bit_clocks_slow_down_speed_up_and_reset_continuously(self):
        if '32' not in self.architectures:
            self.skipTest('Requires gcc-multilib / 32-bit libc development files')
        self.check_scaling('32')
        self.check_scaling('32time64')

    def test_processes_are_independent_and_session_close_restores_normal_speed(self):
        one, control, session = self.spawn('64')
        two, other, _ = self.spawn('64')
        control.set(2)
        self.measure(one,2)
        self.measure(two,1)
        self.assertEqual(other.read()['applied'],1)
        archive = self.root/'archive'
        archive.mkdir(exist_ok=True)
        session.close(archive)
        self.measure(one,1)
        self.assertTrue((archive/'speed-commands.jsonl').exists())

    def test_exec_keeps_control_attached_to_the_same_pid(self):
        process, control, _ = self.spawn('64')
        control.set(2)
        self.measure(process, 2)
        process.stdin.write('exec\n'); process.stdin.flush()
        self.assertEqual(int(process.stdout.readline()), process.pid)
        self.measure(process, 2)
        self.assertEqual(control.read()['applied'], 2)

    def test_ge_wine_cli_starts_prepared_process_and_archives_speed_changes(self):
        fixture = test_launcher.LauncherTests()
        fixture.setUp(); self.addCleanup(fixture.doCleanups)
        fixture.backend.write_text(f'#!{sys.executable}\nimport os\nos.execl({str(self.root / "probe64")!r}, "probe")\n')
        env = dict(os.environ, HOME=str(fixture.home), PATH=str(fixture.root),
                   XDG_STATE_HOME=str(fixture.root/'state'), XDG_CONFIG_HOME=str(fixture.root/'config'),
                   GE_WINE_SPEED_LIBRARY_DIR=str(self.root))
        prefix = fixture.root/'prefix'
        launcher = subprocess.Popen([sys.executable,str(test_launcher.FIXTURE_ENTRY),str(test_launcher.SOURCE),'--speed-control','--prefix',str(prefix),str(fixture.exe)],
                                    env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            pid = int(launcher.stdout.readline())
            control = SpeedControl(pid)
            control.set(2)
            self.measure(launcher,2)
            self.assertEqual(control.read()['applied'],2)
            launcher.stdin.close()
            self.assertEqual(launcher.wait(timeout=10),0,launcher.stderr.read())
            folder, = (prefix/'logs').iterdir()
            commands = [json.loads(line) for line in (folder/'speed-commands.jsonl').read_text().splitlines()]
            self.assertEqual(commands[0]['factor'],2)
            self.assertEqual(commands[0]['pid'],pid)
            events = [json.loads(line)['event'] for line in (folder/'events.jsonl').read_text().splitlines()]
            self.assertIn('speed_control_enabled',events)
        finally:
            if launcher.poll() is None:
                launcher.kill(); launcher.wait()
            launcher.stdout.close(); launcher.stderr.close()

    def test_ge_memory_cli_sets_and_reads_confirmed_speed(self):
        process, control, _ = self.spawn('64')
        source = Path(__file__).resolve().parents[1]/'ge_memory.py'
        result = subprocess.run([sys.executable,str(source),'--pid',str(process.pid),'--speed','.5'], capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(json.loads(result.stdout)['requested'],.5)
        self.measure(process,.5)
        result = subprocess.run([sys.executable,str(source),'--pid',str(process.pid),'--speed-status'], capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        info = json.loads(result.stdout)
        self.assertEqual(info['applied'],.5)
        self.assertFalse(info['pending'])

    @unittest.skipUnless(os.environ.get('DISPLAY'),'Requires X display')
    def test_gui_applies_factor_and_restores_normal_speed_on_close(self):
        import tkinter as tk
        import ge_memory
        process, control, _ = self.spawn('64')
        original = tk.Tk
        failures = []
        def factory():
            root = original()
            def check():
                try:
                    widgets = root.memory_widgets
                    self.assertFalse(widgets['speed_apply'].instate(['disabled']))
                    self.assertTrue(widgets['speed_inline'].winfo_viewable())
                    self.assertFalse(widgets['speed_enabled'].get())
                    widgets['speed_factor'].set('2')
                    widgets['speed_apply'].invoke()
                    self.measure(process,2)
                    self.assertTrue(widgets['speed_enabled'].get())
                    widgets['speed_toggle'].invoke()
                    self.measure(process,1)
                    self.assertFalse(widgets['speed_enabled'].get())
                    self.assertEqual(widgets['speed_factor'].get(),'2')
                    widgets['speed_toggle'].invoke()
                    self.measure(process,2)
                    self.assertTrue(widgets['speed_enabled'].get())
                    widgets['speed_factor'].set('3,25')
                    widgets['speed_inline_apply'].invoke()
                    self.measure(process,3.25)
                    widgets['speed_reset'].invoke()
                    self.measure(process,1)
                    self.assertFalse(widgets['speed_enabled'].get())
                    self.assertEqual(widgets['speed_factor'].get(),'3.25')
                    widgets['speed_factor'].set('.5')
                    widgets['speed_apply'].invoke()
                    self.measure(process,.5)
                except Exception as error:
                    failures.append(str(error))
                finally:
                    for timer in root.tk.call('after','info'):
                        root.after_cancel(timer)
                    root.tk.call(root.protocol('WM_DELETE_WINDOW'))
            root.after(250,check)
            return root
        with patch('tkinter.Tk',factory), patch('tkinter.messagebox.showerror',side_effect=lambda *args:failures.append(str(args))):
            ge_memory.gui(process.pid)
        self.assertEqual(failures,[])
        self.measure(process,1)
        self.assertEqual(control.read()['applied'],1)

    def test_direct_program_launch_prepares_clock_support_without_another_gui(self):
        import ge_memory
        fixture=test_launcher.LauncherTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.backend.write_text(f'#!{sys.executable}\nimport json,os\nprint(json.dumps(dict(marker=os.environ["GE_MEMORY_LAUNCH_ID"],speed=os.environ["GE_WINE_SPEED_DIR"],prefix=os.environ["WINEPREFIX"])))\n')
        environment=dict(HOME=str(fixture.home),PATH=str(fixture.root),
                         XDG_STATE_HOME=str(fixture.root/'state'),GE_WINE_SPEED_LIBRARY_DIR=str(self.root))
        actual_popen = subprocess.Popen
        def fixture_popen(command, **kwargs):
            return actual_popen([command[0],str(test_launcher.FIXTURE_ENTRY),*command[1:]], **kwargs)
        with patch.dict(os.environ,environment), patch('ge_memory.subprocess.Popen',side_effect=fixture_popen):
            process,token,name,log=ge_memory.launch_speed_program(fixture.exe)
            self.assertEqual(process.wait(timeout=20),0,log.read_text())
        records=[json.loads(line) for line in log.read_text().splitlines() if line.startswith('{"marker"')]
        self.assertEqual(records[0]['marker'],token)
        self.assertTrue(records[0]['speed'])
        self.assertEqual(name,fixture.exe.name.casefold())
        self.assertEqual(log.stat().st_mode & 0o777,0o600)

    @unittest.skipUnless(os.environ.get('DISPLAY'),'Requires X display')
    def test_gui_starts_program_and_auto_selects_its_prepared_process(self):
        import tkinter as tk
        import ge_memory
        token='e'*32
        process,control,_=self.spawn('64',dict(GE_MEMORY_LAUNCH_ID=token,WINEPREFIX=str(self.root/'prefix')))
        log=self.root/'start.log';log.touch()
        original=tk.Tk;failures=[]
        def factory():
            root=original()
            def finish():
                for timer in root.tk.call('after','info'):root.after_cancel(timer)
                root.tk.call(root.protocol('WM_DELETE_WINDOW'))
            def check(attempt=0):
                try:
                    widgets=root.memory_widgets
                    if widgets['speed_toggle'].instate(['disabled']):
                        if attempt>=30:raise AssertionError('Launched process was not selected')
                        root.after(100,lambda:check(attempt+1));return
                    widgets['speed_factor'].set('2')
                    widgets['speed_toggle'].invoke();self.measure(process,2)
                    widgets['speed_toggle'].invoke();self.measure(process,1)
                except Exception as error:failures.append(str(error))
                finish()
            def start():
                root.memory_widgets['speed_launch'].invoke()
                root.after(100,check)
            root.after(100,start)
            return root
        rows=[ge_memory.ProcessInfo(process.pid,'probe64',str(self.root/'prefix'),100,False)]
        with patch('tkinter.Tk',factory),patch('tkinter.filedialog.askopenfilename',return_value=str(self.root/'probe64')), \
             patch.object(ge_memory,'launch_speed_program',return_value=(process,token,'probe64',log)) as launch, \
             patch.object(ge_memory,'process_list',return_value=rows), \
             patch('tkinter.messagebox.showerror',side_effect=lambda *args:failures.append(str(args))):
            ge_memory.gui()
        launch.assert_called_once_with(str(self.root/'probe64'),None,None)
        self.assertEqual(failures,[])

    @unittest.skipUnless(shutil.which('gdb'),'Requires GDB for late attachment')
    def test_attach_to_running_unprepared_process_scales_and_disables_without_restart(self):
        env=dict(os.environ);env.pop('GE_WINE_SPEED_DIR',None);env.pop('LD_PRELOAD',None)
        process=subprocess.Popen([str(self.root/'probe64')],env=env,stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        self.addCleanup(lambda:process.poll() is None and process.kill())
        try:
            self.assertEqual(int(process.stdout.readline()),process.pid)
            self.measure(process,1)
            with patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'attached-state')):
                control=attach_speed(process.pid,libraries=self.root)
                record=json.loads(attachment_record(process.pid,control.stamp).read_text())
                self.assertGreater(record['hooks'],0)
                self.assertEqual(Path(record['debugger_log']).stat().st_mode & 0o777,0o600)
                self.assertEqual(debugger_summary(record['debugger_log'])[0],record['hooks'])
                control.set(2);self.measure(process,2)
                # A new controller discovers the attachment without an inherited environment variable.
                reopened=SpeedControl(process.pid)
                reopened.set(.5);self.measure(process,.5)
                reopened.set(1);self.measure(process,1)
                self.assertIsNone(process.poll())
                self.assertEqual(attach_speed(process.pid,libraries=self.root).path,control.path)
        finally:
            process.kill();process.wait()
            process.stdin.close();process.stdout.close();process.stderr.close()

    @unittest.skipUnless(os.environ.get('DISPLAY') and shutil.which('gdb'),'Requires X display and GDB')
    def test_gui_checkbox_attaches_to_running_unprepared_process(self):
        import tkinter as tk
        import ge_memory
        env=dict(os.environ,WINEPREFIX=str(self.root/'late-gui-prefix'))
        env.pop('GE_WINE_SPEED_DIR',None);env.pop('LD_PRELOAD',None)
        process=subprocess.Popen([str(self.root/'probe64')],env=env,stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        original=tk.Tk;failures=[]
        self.assertEqual(int(process.stdout.readline()),process.pid)
        def factory():
            root=original()
            def finish():
                for timer in root.tk.call('after','info'):root.after_cancel(timer)
                root.tk.call(root.protocol('WM_DELETE_WINDOW'))
            def check(attempt=0):
                try:
                    widgets=root.memory_widgets
                    if not widgets['speed_enabled'].get() or widgets['speed_toggle'].instate(['disabled']):
                        if attempt>=100:raise AssertionError('GUI attachment did not finish')
                        root.after(100,lambda:check(attempt+1));return
                    self.measure(process,2)
                    widgets['speed_toggle'].invoke();self.measure(process,1)
                    widgets['speed_toggle'].invoke();self.measure(process,2)
                except Exception as error:failures.append(str(error))
                finish()
            def start():
                widgets=root.memory_widgets
                widgets['speed_factor'].set('2');widgets['speed_toggle'].invoke()
                root.after(100,check)
            root.after(100,start)
            return root
        try:
            with patch.dict(os.environ,GE_WINE_SPEED_LIBRARY_DIR=str(self.root),XDG_STATE_HOME=str(self.root/'late-gui-state')), \
                 patch('tkinter.Tk',factory), \
                 patch('tkinter.messagebox.showerror',side_effect=lambda *args:failures.append(str(args))):
                ge_memory.gui(process.pid)
            self.assertEqual(failures,[])
            self.measure(process,1)
        finally:
            process.kill();process.wait()
            process.stdin.close();process.stdout.close();process.stderr.close()

    def test_pid_namespace_mapping_and_session_reset(self):
        process, original, session = self.spawn('64')
        namespace_pid = process.pid + 1000000
        namespace_path = session.path/f'{namespace_pid}-{original.stamp}.control'
        with original.path.open('r+b') as output:
            output.seek(8); output.write(struct.pack('<Q',namespace_pid))
        original.path.rename(namespace_path)
        read_text = Path.read_text
        def read_status(path,*args,**kwargs):
            text = read_text(path,*args,**kwargs)
            if str(path) == f'/proc/{process.pid}/status':
                text = '\n'.join(line for line in text.splitlines() if not line.startswith('NSpid:'))
                text += f'\nNSpid:\t{process.pid}\t{namespace_pid}\n'
            return text
        with patch.object(Path,'read_text',read_status):
            control = SpeedControl(process.pid)
            self.assertEqual(control.namespace_pid,namespace_pid)
            control.set(2)
            self.measure(process,2)
            self.assertEqual(control.read()['pid'],process.pid)
            session.close()
            self.measure(process,1)

    def test_factor_validation_and_pid_identity(self):
        for value in ('nan','inf','0','-1','21','not-a-number'):
            with self.assertRaises(ValueError): validate_factor(value)
        self.assertEqual(validate_factor('0,5'),.5)
        process, control, session = self.spawn('64')
        with self.assertRaises(ProcessLookupError):
            SpeedControl(process.pid, session.path, expected_stamp='stale')
        self.assertEqual(control.stamp,identity(process.pid))

    def test_attachment_rejects_stale_identity_before_starting_debugger(self):
        process,control,_=self.spawn('64')
        with patch('ge_speed.subprocess.Popen') as debugger:
            with self.assertRaises(ProcessLookupError):
                attach_speed(process.pid,expected_stamp='stale',libraries=self.root)
            debugger.assert_not_called()

    def test_debugger_summary_retains_errors_hidden_by_thread_notifications(self):
        path=self.root/'debugger-failure.log'
        error='dlopen failed: version GLIBC_2.38 not found in target runtime'
        data='[New LWP 1]\n'*5000+error+'\n'+'[New LWP 2]\n'*5000
        path.write_text(data)
        hooks,summary=debugger_summary(path)
        self.assertIsNone(hooks)
        self.assertIn(error,summary)
        self.assertNotIn('New LWP',summary)
        self.assertEqual(path.read_text(),data)
        self.assertLessEqual(len(summary),750)
        self.assertNotIn('verweigert',debugger_failure(None))
        self.assertIn('Importe',debugger_failure(0))

    def test_unprepared_process_is_reported_without_injection(self):
        with self.assertRaisesRegex(ValueError,'noch nicht verbunden'):
            SpeedControl(os.getpid())
