import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ge_wine_input import FocusProbe
from ge_wine_logging import RunLog
from ge_wine_overlay import MarkerOverlay,BUTTONS
from ge_wine_sessions import identity


@unittest.skipUnless(sys.platform=='linux' and os.environ.get('DISPLAY'),'Requires Linux/X11')
class OverlayTests(unittest.TestCase):
    def setUp(self):
        try:from Xlib import display,X
        except ImportError:self.skipTest('Requires python-xlib')
        self.X=X;self.display=display.Display();self.addCleanup(self.display.close)
        root=self.display.screen().root
        self.game=root.create_window(40,60,900,600,0,self.display.screen().root_depth,
                                     background_pixel=self.display.screen().white_pixel,
                                     event_mask=X.KeyPressMask|X.KeyReleaseMask)
        self.game.change_property(self.display.intern_atom('_NET_WM_PID'),self.display.intern_atom('CARDINAL'),32,[os.getpid()])
        self.game.map();self.game.set_input_focus(X.RevertToParent,X.CurrentTime);self.display.sync()
        self.addCleanup(lambda:self.game and self.game.destroy())
        self.probe=FocusProbe(os.environ);self.addCleanup(self.probe.close)
        self.rows={(os.getpid(),identity(os.getpid())):dict(association='session',command=['Game.exe'])}
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.log=RunLog(dict(WINEPREFIX=self.temp.name),['Game.exe'],self.temp.name,'standard','d'*32)
        self.addCleanup(self.log.close)
        self.overlay=MarkerOverlay(self.probe,lambda kind,fields:self.log.mark(kind,source='overlay_button',**fields))
        self.addCleanup(self.overlay.close)
        self.overlay.update(self.probe.sample(self.rows));self.probe.display.sync();self.overlay.pump()

    def test_overlay_tracks_game_top_center_and_hides_when_game_is_not_focused(self):
        self.assertTrue(self.overlay.visible)
        self.assertLess(self.overlay.width,300);self.assertLess(self.overlay.height,32)
        self.assertEqual(self.overlay.window.get_attributes().override_redirect,1)
        self.assertEqual(self.overlay.window.get_wm_hints()['input'],0)
        geometry=self.overlay.window.get_geometry()
        self.assertEqual(geometry.x,40+(900-self.overlay.width)//2)
        self.assertEqual(geometry.y,68)
        self.assertNotIn(self.overlay.window.id,[row['window'] for row in self.probe.windows(self.rows)])
        self.game.configure(x=80,width=1000);self.display.sync()
        self.overlay.update(self.probe.sample(self.rows));self.probe.display.sync()
        self.assertEqual(self.overlay.window.get_geometry().x,80+(1000-self.overlay.width)//2)
        self.overlay.pinned=False
        self.overlay.update(None);self.probe.display.sync()
        self.assertEqual(self.overlay.window.get_attributes().map_state,self.X.IsUnmapped)

    def test_three_overlay_buttons_preserve_keyboard_focus_and_game_key_release(self):
        from Xlib import XK
        from Xlib.ext import xtest
        key=self.display.keysym_to_keycode(XK.string_to_keysym('w'))
        xtest.fake_input(self.display,self.X.KeyPress,key);self.display.sync()
        geometry=self.overlay.window.get_geometry();left=4
        try:
            for label,kind,color,width in BUTTONS:
                xtest.fake_input(self.display,self.X.MotionNotify,x=geometry.x+left+20,y=geometry.y+20)
                xtest.fake_input(self.display,self.X.ButtonPress,1)
                xtest.fake_input(self.display,self.X.ButtonRelease,1)
                self.display.sync();self.probe.display.sync();self.overlay.pump()
                self.assertEqual(self.display.get_input_focus().focus.id,self.game.id)
                left+=width+3
        finally:
            xtest.fake_input(self.display,self.X.KeyRelease,key);self.display.sync()
        rows=[json.loads(line) for line in (self.log.path/'input.jsonl').read_text().splitlines()]
        self.assertEqual([row['kind'] for row in rows],['working','input-bug','gameguard-2'])
        self.assertTrue(all(row['source']=='overlay_button' and row['focus_before']==self.game.id and row['focus_after']==self.game.id for row in rows))
        events=[]
        while self.display.pending_events():events.append(self.display.next_event())
        self.assertTrue(any(event.type==self.X.KeyRelease and event.detail==key for event in events))

    def click(self, window, x=20, y=18):
        from Xlib.ext import xtest
        geometry=window.get_geometry()
        xtest.fake_input(self.display,self.X.MotionNotify,x=geometry.x+x,y=geometry.y+y)
        xtest.fake_input(self.display,self.X.ButtonPress,1)
        xtest.fake_input(self.display,self.X.ButtonRelease,1)
        self.display.sync()

    def wait_for(self, action):
        end=time.monotonic()+5
        while time.monotonic()<end:
            result=action()
            if result:return result
            time.sleep(.025)
        self.fail('X11 recovery panel did not reach expected state')

    def test_modal_guard_dialog_without_own_pid_keeps_panel_on_top_and_clickable(self):
        root=self.display.screen().root
        dialog=root.create_window(100,100,300,160,0,self.display.screen().root_depth)
        self.addCleanup(dialog.destroy)
        dialog.set_wm_name('nProtect GameGuard error (2)')
        dialog.set_wm_transient_for(self.game)
        dialog.map();dialog.configure(stack_mode=self.X.Above)
        dialog.set_input_focus(self.X.RevertToParent,self.X.CurrentTime);self.display.sync()
        current=self.probe.sample(self.rows)
        self.assertEqual(current['role'],'helper')
        self.assertEqual(current['owner_relation'],'transient_for_owned_window')
        self.overlay.last_raise=0
        self.overlay.update(current);self.probe.display.sync()
        stacking=[window.id for window in root.query_tree().children]
        self.assertGreater(stacking.index(self.overlay.window.id),stacking.index(dialog.id))
        self.click(self.overlay.window)
        self.probe.display.sync();self.overlay.pump()
        row=json.loads((self.log.path/'input.jsonl').read_text().splitlines()[-1])
        self.assertEqual(row['context'],'owned_dialog_or_launcher')
        self.assertEqual(row['focus_before'],dialog.id)
        self.assertEqual(row['focus_after'],dialog.id)
        described=[row for row in self.probe.window_diagnostics(self.rows) if row['window']==dialog.id]
        self.assertIn('GameGuard',described[0]['title'])

    def test_destroyed_game_window_does_not_remove_the_marker_buttons(self):
        game=self.game;self.game=None
        game.destroy();self.display.sync()
        self.overlay.update(None);self.probe.display.sync()
        self.assertTrue(self.overlay.visible)
        self.click(self.overlay.window)
        self.probe.display.sync();self.overlay.pump()
        row=json.loads((self.log.path/'input.jsonl').read_text().splitlines()[-1])
        self.assertEqual(row['context'],'game_window_destroyed')

    def test_pinned_panel_survives_unknown_focus_and_close_x_is_respected(self):
        self.overlay.update(None);self.probe.display.sync()
        self.assertTrue(self.overlay.visible)
        self.click(self.overlay.window,self.overlay.width-12)
        self.probe.display.sync();self.overlay.pump()
        self.assertTrue(self.overlay.dismissed)
        self.overlay.update(self.probe.sample(self.rows));self.probe.display.sync()
        self.assertFalse(self.overlay.visible)

    def test_recovery_process_writes_markers_after_log_closes_and_x_button_exits(self):
        self.log.overlay_anchor=self.overlay.anchor
        self.log.input_environment.update(DISPLAY=os.environ['DISPLAY'],XDG_STATE_HOME=str(Path(self.temp.name)/'state'))
        self.overlay.dismissed=True;self.overlay.update(None)
        self.log.close(1)
        process=self.log.recovery_process
        self.assertIsNotNone(process)
        def cleanup():
            if process.poll() is None:process.terminate()
            process.wait(timeout=5)
        self.addCleanup(cleanup)
        root=self.display.screen().root
        def find():
            for window in root.query_tree().children:
                if window.get_wm_name()=='GE-Wine: Sitzung beendet - Diagnosemarkierungen (2 Minuten)':return window
        window=self.wait_for(find)
        self.click(window,166)
        path=self.log.path/'postmortem.jsonl'
        self.wait_for(lambda:path.exists() and path.read_text().strip())
        row=json.loads(path.read_text().splitlines()[0])
        self.assertEqual(row['kind'],'gameguard-2')
        self.assertTrue(row['after_session_end'])
        self.assertEqual(row['context'],'after_session_end')
        self.click(window,window.get_geometry().width-12)
        self.assertEqual(process.wait(timeout=5),0)
