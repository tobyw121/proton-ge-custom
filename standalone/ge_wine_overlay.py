# SPDX-License-Identifier: GPL-3.0-or-later
"""External X11 marker panel; survives owned dialogs without stealing keyboard focus."""
import os
import time

BUTTONS = (('Spiel okay','working','#166534',76),('Laufbug','input-bug','#92400e',60),
           ('Gamehack detected','gameguard-2','#991b1b',120))


class MarkerOverlay:
    def __init__(self, probe, callback, pinned=True):
        from Xlib import X, Xutil
        self.probe=probe;self.display=probe.display;self.root=probe.root;self.X=X
        self.colors={}
        self.callback=callback;self.target=None;self.visible=False;self.pressed=None;self.flash=None
        self.anchor=None;self.dismissed=False;self.last_raise=0
        self.pinned=pinned
        self.error=None
        self.width=sum(item[3] for item in BUTTONS)+38;self.height=28
        self.window=self.root.create_window(0,0,self.width,self.height,1,self.display.screen().root_depth,
                    override_redirect=True,background_pixel=self.color('#111827'),border_pixel=self.color('#334155'),
                    event_mask=X.ExposureMask|X.ButtonPressMask|X.ButtonReleaseMask)
        probe.ignored_windows.add(self.window.id)
        self.window.set_wm_name('GE-Wine markers')
        self.window.set_wm_class('ge-wine-markers','GE-WineMarkers')
        self.window.set_wm_hints(flags=Xutil.InputHint,input=0)
        self.window.change_property(self.display.intern_atom('_NET_WM_PID'),self.display.intern_atom('CARDINAL'),32,[os.getpid()])
        self.window.change_property(self.display.intern_atom('_NET_WM_WINDOW_TYPE'),self.display.intern_atom('ATOM'),32,
                                    [self.display.intern_atom('_NET_WM_WINDOW_TYPE_NOTIFICATION')])
        self.gc=self.window.create_gc(foreground=self.color('#ffffff'))
        self.position=None

    def color(self, value):
        if value not in self.colors:self.colors[value]=self.display.screen().default_colormap.alloc_named_color(value).pixel
        return self.colors[value]

    def draw(self):
        x=4
        for index,(label,kind,color,width) in enumerate(BUTTONS):
            self.gc.change(foreground=self.color(color));self.window.fill_rectangle(self.gc,x,3,width-4,22)
            self.gc.change(foreground=self.color('#ffffff'))
            self.window.draw_text(self.gc,x+5,18,label)
            if self.flash and self.flash[0]==index and time.monotonic()<self.flash[1]:
                self.window.rectangle(self.gc,x,3,width-5,21)
            x+=width+3
        self.gc.change(foreground=self.color('#cbd5e1'))
        self.window.draw_text(self.gc,self.width-16,18,'X')
        self.display.flush()

    def update(self, target, recovery=False):
        if not target and not recovery and not self.dismissed and self.anchor:
            try:
                if not self.anchor.get('destroyed'):
                    self.display.create_resource_object('window',self.anchor['target']['window']).get_attributes()
            except Exception as error:
                from Xlib import error as xerror
                if not isinstance(error,xerror.XError):raise
                # The game window was destroyed: keep the buttons at their last
                # position while the launcher/runtime may still be alive.
                self.anchor['destroyed']=True
            if self.pinned or self.anchor.get('destroyed'):
                target=dict(self.anchor['target'],focused=True,_anchor_gone=self.anchor.get('destroyed',False),_outside=True)
        if self.dismissed or (not recovery and (not target or target.get('focused') is False)):
            if self.visible:self.window.unmap();self.display.flush()
            self.visible=False;self.target=None;self.pressed=None;return
        try:
            if target and (target.get('role')=='game' or not self.anchor) and not recovery and not target.get('_outside'):
                try:
                    game=self.display.create_resource_object('window',target['window'])
                    geometry=game.get_geometry()
                    if (geometry.width>=self.width+20 and geometry.height>=self.height+24) or not self.anchor:
                        origin=self.root.translate_coords(game,0,0)
                        y=origin.y if target.get('role')=='game' else origin.y-self.height-12
                        self.anchor=dict(target=dict(target),x=origin.x,y=y,width=max(self.width,geometry.width))
                except Exception as error:
                    from Xlib import error as xerror
                    if not isinstance(error,xerror.XError):raise
            if not self.anchor:
                self.update(None);return
            screen=self.root.get_geometry()
            x=max(0,min(screen.width-self.width-2,self.anchor['x']+(self.anchor['width']-self.width)//2))
            y=max(0,min(screen.height-self.height-2,self.anchor['y']+8))
            position=(x,y)
            self.target=dict(target or self.anchor['target'])
            self.target['anchor_window']=self.anchor['target']['window']
            self.target['context']=('after_session_end' if recovery else 'game_window_destroyed' if target.get('_anchor_gone')
                                    else 'outside_session_focus' if target.get('_outside')
                                    else 'game' if target.get('window')==self.target['anchor_window'] else 'owned_dialog_or_launcher')
            if position!=self.position:
                self.window.configure(x=x,y=y,stack_mode=self.X.Above);self.position=position
            if not self.visible:
                self.window.map();self.window.configure(stack_mode=self.X.Above);self.visible=True;self.draw()
            # A newly mapped modal Wine/GameGuard window can cover an existing
            # override-redirect panel without changing its coordinates.
            if time.monotonic()-self.last_raise>=.25:
                self.window.configure(stack_mode=self.X.Above);self.last_raise=time.monotonic()
            self.display.flush()
        except Exception as error:
            from Xlib import error as xerror
            if not isinstance(error,xerror.XError):raise
            self.update(None)

    def hit(self, x, y):
        if not 3<=y<25:return None
        if self.width-22<=x<self.width-2:return len(BUTTONS)
        left=4
        for index,item in enumerate(BUTTONS):
            if left<=x<left+item[3]-4:return index
            left+=item[3]+3
        return None

    def focus_id(self):
        focus=self.display.get_input_focus().focus
        return getattr(focus,'id',int(focus) if isinstance(focus,int) else None)

    def pump(self):
        while self.display.pending_events():
            event=self.display.next_event()
            if getattr(getattr(event,'window',None),'id',None)!=self.window.id:continue
            if event.type==self.X.Expose:self.draw()
            elif event.type==self.X.ButtonPress and event.detail==1 and self.visible:
                self.pressed=(self.hit(event.event_x,event.event_y),self.focus_id())
            elif event.type==self.X.ButtonRelease and event.detail==1:
                hit=self.hit(event.event_x,event.event_y);pressed=self.pressed;self.pressed=None
                if self.visible and self.target and hit is not None and pressed and hit==pressed[0]:
                    if hit==len(BUTTONS):
                        self.dismissed=True;self.update(None);continue
                    try:
                        self.callback(BUTTONS[hit][1],dict(window=self.target['window'],pid=self.target['pid'],
                                      anchor_window=self.target['anchor_window'],context=self.target['context'],
                                      focus_before=pressed[1],focus_after=self.focus_id()))
                        self.error=None
                        self.window.change_attributes(border_pixel=self.color('#334155'))
                    except (OSError,ValueError) as error:
                        # A briefly locked archive must not close the recovery UI.
                        self.error=str(error)
                        self.window.change_attributes(border_pixel=self.color('#ef4444'))
                    self.flash=(hit,time.monotonic()+.8);self.draw()
        if self.flash and time.monotonic()>=self.flash[1]:self.flash=None;self.draw()

    def close(self):
        self.probe.ignored_windows.discard(self.window.id)
        self.gc.free();self.window.destroy();self.display.flush()


def spawn_recovery(directory, anchor, environment, seconds=120):
    import json
    from pathlib import Path
    import subprocess
    import sys
    from ge_wine_sessions import TAG
    env=dict(os.environ)
    for key in (TAG,'WINEPREFIX','PROTONPATH','LD_PRELOAD','GE_WINE_SPEED_DIR','GE_MEMORY_LAUNCH_ID'):
        env.pop(key,None)
    for key in ('DISPLAY','XAUTHORITY','XDG_RUNTIME_DIR','XDG_STATE_HOME'):
        if environment.get(key):env[key]=environment[key]
    return subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--recovery',str(directory),
                             '--anchor',json.dumps(anchor),'--seconds',str(seconds)],
                            env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                            start_new_session=True)


def recovery_panel(directory, anchor, seconds=120):
    import signal
    from pathlib import Path
    from ge_wine_input import FocusProbe
    from ge_wine_markers import append_closed_marker
    from ge_wine_sessions import Session
    root=Path(directory)
    # Keep one writer open so automatic retention protects this diagnostic session.
    descriptor=os.open(root/'postmortem.jsonl',os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    probe=None;overlay=None;session=None;stopped=False
    def stop(*_):
        nonlocal stopped
        stopped=True
    try:
        signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
        probe=FocusProbe(os.environ)
        session=Session()  # --kill-all and the retained release guard also own this panel.
        overlay=MarkerOverlay(probe,lambda kind,fields:append_closed_marker(root,kind,source='postmortem_overlay',**fields))
        overlay.anchor=anchor
        overlay.window.set_wm_name('GE-Wine: Sitzung beendet - Diagnosemarkierungen (2 Minuten)')
        end=time.monotonic()+seconds
        while not stopped and not overlay.dismissed and time.monotonic()<end:
            overlay.update(None,recovery=True);overlay.pump();time.sleep(.05)
    finally:
        if overlay:overlay.close()
        if probe:probe.close()
        if session:session.close()
        os.close(descriptor)


if __name__=='__main__':
    import argparse
    import json
    parser=argparse.ArgumentParser(description='Externe GE-Wine-Diagnoseleiste nach Sitzungsende.')
    parser.add_argument('--recovery',required=True)
    parser.add_argument('--anchor',required=True,type=json.loads)
    parser.add_argument('--seconds',type=int,default=120)
    args=parser.parse_args()
    if not 1<=args.seconds<=600:parser.error('Ungültige Anzeigedauer.')
    recovery_panel(args.recovery,args.anchor,args.seconds)
