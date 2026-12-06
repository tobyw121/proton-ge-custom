import json
import os
from pathlib import Path
import sys
import tempfile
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
        self.addCleanup(self.game.destroy)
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
