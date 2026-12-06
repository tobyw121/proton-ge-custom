# SPDX-License-Identifier: GPL-3.0-or-later
"""External X11 marker panel. No keyboard focus, WM activation or game injection."""
import os
import time

BUTTONS = (('Spiel okay','working','#166534',76),('Laufbug','input-bug','#92400e',60),
           ('Gamehack detected','gameguard-2','#991b1b',120))


class MarkerOverlay:
    def __init__(self, probe, callback):
        from Xlib import X, Xutil
        self.probe=probe;self.display=probe.display;self.root=probe.root;self.X=X
        self.colors={}
        self.callback=callback;self.target=None;self.visible=False;self.pressed=None;self.flash=None
        self.width=sum(item[3] for item in BUTTONS)+16;self.height=28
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
        self.display.flush()

    def update(self, target):
        if not target or target.get('role')!='game':
            if self.visible:self.window.unmap();self.display.flush()
            self.visible=False;self.target=None;self.pressed=None;return
        try:
            game=self.display.create_resource_object('window',target['window'])
            geometry=game.get_geometry()
            if geometry.width<self.width+20 or geometry.height<self.height+24:
                self.update(None);return
            origin=self.root.translate_coords(game,0,0)
            screen=self.root.get_geometry()
            x=max(0,min(screen.width-self.width-2,origin.x+(geometry.width-self.width)//2))
            y=max(0,min(screen.height-self.height-2,origin.y+8))
            position=(target['window'],x,y)
            self.target=dict(target)
            if position!=self.position:
                self.window.configure(x=x,y=y,stack_mode=self.X.Above);self.position=position
            if not self.visible:
                self.window.map();self.window.configure(stack_mode=self.X.Above);self.visible=True;self.draw()
            self.display.flush()
        except Exception as error:
            from Xlib import error as xerror
            if not isinstance(error,xerror.XError):raise
            self.update(None)

    def hit(self, x, y):
        if not 3<=y<25:return None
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
                    self.callback(BUTTONS[hit][1],dict(window=self.target['window'],pid=self.target['pid'],
                                  focus_before=pressed[1],focus_after=self.focus_id()))
                    self.flash=(hit,time.monotonic()+.8);self.draw()
        if self.flash and time.monotonic()>=self.flash[1]:self.flash=None;self.draw()

    def close(self):
        self.probe.ignored_windows.discard(self.window.id)
        self.gc.free();self.window.destroy();self.display.flush()
