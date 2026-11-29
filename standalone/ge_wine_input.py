# SPDX-License-Identifier: GPL-3.0-or-later
"""X11 focus diagnostics for session-owned windows; never synthesize keyboard events."""
import os
import time
from pathlib import Path
from ge_wine_sessions import identity

MOVEMENT = ('w','a','s','d','Up','Down','Left','Right','Control_L','Control_R','Shift_L','Shift_R','space')


class FocusProbe:
    def __init__(self, environment):
        from Xlib import display, X, XK
        if not environment.get('DISPLAY'):
            raise ValueError('Kein X11-Display; native Wayland-/macOS-Fenster werden nicht erfasst.')
        self.display=display.Display(environment['DISPLAY']);self.X=X
        self.root=self.display.screen().root
        self.auto_focused=set()
        self.owner_keys=None;self.owner_cache={};self.owner_until=0
        self.atoms={name:self.display.intern_atom(name) for name in ('_NET_WM_PID','_NET_CLIENT_LIST_STACKING','_NET_ACTIVE_WINDOW')}
        self.keys={name:self.display.keysym_to_keycode(XK.string_to_keysym(name)) for name in MOVEMENT}

    def owners(self, processes):
        keys=tuple(sorted(processes))
        if keys==self.owner_keys and time.monotonic()<self.owner_until:return self.owner_cache
        result={}
        for (pid,stamp),row in processes.items():
            if identity(pid)!=stamp:continue
            # X11 clients in a Steam runtime can report their inner PID.
            aliases=[pid]
            try:
                for line in Path(f'/proc/{pid}/status').read_text().splitlines():
                    if line.startswith('NSpid:'):aliases.extend(map(int,line.split()[1:]));break
            except (OSError,ValueError):continue
            for alias in set(aliases):result.setdefault(alias,[]).append((pid,stamp,row))
        self.owner_keys=keys;self.owner_cache=result;self.owner_until=time.monotonic()+1
        return result

    def owner(self, window, owners):
        try:
            prop=window.get_full_property(self.atoms['_NET_WM_PID'],self.X.AnyPropertyType)
            if prop is None or not len(prop.value):return None
            matches=owners.get(int(prop.value[0]),[])
            # Never choose between ambiguous PIDs from different PID namespaces.
            if len(matches)!=1:return None
            pid,stamp,row=matches[0]
            if identity(pid)!=stamp:return None
            return dict(pid=pid,start_ticks=stamp,window=window.id)
        except Exception as error:
            from Xlib import error as xerror
            if isinstance(error,xerror.XError):return None
            raise

    def windows(self, processes):
        owners=self.owners(processes)
        prop=self.root.get_full_property(self.atoms['_NET_CLIENT_LIST_STACKING'],self.X.AnyPropertyType)
        ids=list(prop.value) if prop is not None else [child.id for child in self.root.query_tree().children]
        rows=[]
        for wid in ids:
            try:
                window=self.display.create_resource_object('window',int(wid))
                if window.get_attributes().map_state!=self.X.IsViewable:continue
                row=self.owner(window,owners)
                if row:rows.append(row)
            except Exception as error:
                from Xlib import error as xerror
                if not isinstance(error,xerror.XError):raise
        return rows

    def sample(self, processes, detailed=False):
        owners=self.owners(processes)
        window=self.display.get_input_focus().focus
        row=None
        # Focus is often on a child without _NET_WM_PID; find its owning top-level window.
        for _ in range(32):
            if not hasattr(window,'id') or window.id==self.root.id:break
            row=self.owner(window,owners)
            if row:break
            try:window=window.query_tree().parent
            except Exception as error:
                from Xlib import error as xerror
                if isinstance(error,xerror.XError):break
                raise
        if row is None:return dict(focused=False)
        bitmap=self.display.query_keymap()
        pressed=[name for name,code in self.keys.items() if code and bitmap[code//8] & (1 << (code%8))]
        result=dict(focused=True,**row,movement_keys_down=len(pressed))
        if detailed:result['movement_keys']=pressed
        return result

    def activate(self, processes):
        from Xlib.protocol import event
        windows=self.windows(processes)
        if not windows:raise ValueError('Kein sichtbares Fenster dieser GE-Wine-Sitzung gefunden.')
        current=self.sample(processes)
        target=next((row for row in windows if row['window']==current.get('window')),windows[-1])
        window=self.display.create_resource_object('window',target['window'])
        message=event.ClientMessage(window=window,client_type=self.atoms['_NET_ACTIVE_WINDOW'],
                                    data=(32,[2,self.X.CurrentTime,0,0,0]))
        self.root.send_event(message,event_mask=self.X.SubstructureRedirectMask|self.X.SubstructureNotifyMask)
        self.display.flush()
        return dict(**target,result='requested',method='EWMH; window manager decides')

    def auto_focus(self, processes):
        # Existing processes in the same prefix do not belong to this startup.
        eligible={key:row for key,row in processes.items() if row.get('association')=='session'}
        if not eligible:return []
        pending=[row for row in self.windows(eligible)
                 if (row['pid'],row['start_ticks']) not in self.auto_focused]
        if not pending:return []
        # Consider simultaneous startup helpers together; request only the topmost new client.
        target=pending[-1]
        key=(target['pid'],target['start_ticks'])
        result=self.activate({key:eligible[key]})
        self.auto_focused.update((row['pid'],row['start_ticks']) for row in pending)
        return [result]

    def close(self):
        self.display.close()
