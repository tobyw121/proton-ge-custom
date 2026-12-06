# SPDX-License-Identifier: GPL-3.0-or-later
"""X11 focus diagnostics for session-owned windows; never synthesize keyboard events."""
import os
import time
from pathlib import Path
from ge_wine_sessions import identity

LAUNCHERS = {'vfunlauncher.exe','vlauncher.exe','icaruslauncher.exe'}
HELPERS = {'crashpad_handler.exe','werfault.exe','wineboot.exe','start.exe','lsass.exe','svchost.exe','explorer.exe','services.exe','winedevice.exe','xalia.exe','tabtip.exe','rpcss.exe','umu.exe'}

def process_role(row):
    command=row.get('command',[])
    if any(str(arg).startswith('--type=') for arg in command):return 'helper'
    names=[str(arg).replace('\\','/').rsplit('/',1)[-1].lower().strip(chr(34)) for arg in command]
    name=next((name for name in names if name.endswith(('.exe','.des'))),row.get('name','').lower())
    if name in LAUNCHERS:return 'launcher'
    if name in HELPERS or name.endswith('.des'):return 'helper'
    return 'game' if name.endswith('.exe') else 'unknown'

MOVEMENT = ('w','a','s','d','Up','Down','Left','Right','Control_L','Control_R','Shift_L','Shift_R','space')


class FocusProbe:
    def __init__(self, environment):
        from Xlib import display, X, XK
        if not environment.get('DISPLAY'):
            raise ValueError('Kein X11-Display; native Wayland-/macOS-Fenster werden nicht erfasst.')
        self.display=display.Display(environment['DISPLAY']);self.X=X
        self.root=self.display.screen().root
        self.auto_focus_done=False
        self.quiet_since=None
        self.startup_owners={os.getpid()}
        parent=os.getppid()
        for _ in range(32):
            if parent<=1 or parent in self.startup_owners or identity(parent) is None:break
            self.startup_owners.add(parent)
            try:parent=int(Path(f'/proc/{parent}/stat').read_text().rsplit(') ',1)[1].split()[1])
            except (OSError,ValueError,IndexError):break
        self.ignored_windows=set()
        self.owner_rows={}
        self.owner_keys=None;self.owner_cache={};self.owner_until=0
        self.atoms={name:self.display.intern_atom(name) for name in ('_NET_WM_PID','_NET_CLIENT_LIST_STACKING','_NET_ACTIVE_WINDOW')}
        self.initial_active=self.active_window_id()
        self.keys={name:self.display.keysym_to_keycode(XK.string_to_keysym(name)) for name in MOVEMENT}

    def owners(self, processes):
        self.owner_rows=processes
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
            for alias in set(aliases):result.setdefault(alias,[]).append((pid,stamp))
        self.owner_keys=keys;self.owner_cache=result;self.owner_until=time.monotonic()+1
        return result

    def owner(self, window, owners):
        if window.id in self.ignored_windows:return None
        try:
            prop=window.get_full_property(self.atoms['_NET_WM_PID'],self.X.AnyPropertyType)
            if prop is None or not len(prop.value):return None
            matches=owners.get(int(prop.value[0]),[])
            # Never choose between ambiguous PIDs from different PID namespaces.
            if len(matches)!=1:return None
            pid,stamp=matches[0]
            row=self.owner_rows.get((pid,stamp),{})
            if identity(pid)!=stamp:return None
            return dict(pid=pid,start_ticks=stamp,window=window.id,role=process_role(row))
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
        preferred=[row for row in windows if row.get('role')=='game'] or windows
        target=next((row for row in preferred if row['window']==current.get('window')),preferred[-1])
        window=self.display.create_resource_object('window',target['window'])
        message=event.ClientMessage(window=window,client_type=self.atoms['_NET_ACTIVE_WINDOW'],
                                    data=(32,[2,self.X.CurrentTime,0,0,0]))
        self.root.send_event(message,event_mask=self.X.SubstructureRedirectMask|self.X.SubstructureNotifyMask)
        self.display.flush()
        return dict(**target,result='requested',method='EWMH; window manager decides')

    def active_window_id(self):
        prop=self.root.get_full_property(self.atoms['_NET_ACTIVE_WINDOW'],self.X.AnyPropertyType)
        if prop is not None and len(prop.value):return int(prop.value[0])
        focus=self.display.get_input_focus().focus
        return getattr(focus,'id',None)

    def foreground_pid(self):
        window=self.display.get_input_focus().focus
        for _ in range(32):
            if not hasattr(window,'id') or window.id==self.root.id:return None
            try:
                prop=window.get_full_property(self.atoms['_NET_WM_PID'],self.X.AnyPropertyType)
                if prop is not None and len(prop.value):return int(prop.value[0])
                window=window.query_tree().parent
            except Exception as error:
                from Xlib import error as xerror
                if isinstance(error,xerror.XError):return None
                raise
        return None

    def auto_focus(self, processes):
        if self.auto_focus_done:return []
        eligible={key:row for key,row in processes.items()
                  if row.get('association')=='session' and process_role(row)=='game'}
        if not eligible or not self.windows(eligible):return []
        current=self.sample(processes)
        if current.get('focused') and current.get('role')=='game':
            self.auto_focus_done=True
            return [dict(result='already_focused',window=current['window'],pid=current['pid'])]
        # Never move held keys between windows. Wait for a stable quiet interval.
        if any(self.display.query_keymap()):self.quiet_since=None;return []
        now=time.monotonic()
        if self.quiet_since is None:self.quiet_since=now;return []
        if now-self.quiet_since<.3:return []
        foreground=self.foreground_pid()
        permitted=((current.get('focused') and current.get('role')=='launcher') or foreground==os.getpid()
                   or (foreground in self.startup_owners and self.active_window_id()==self.initial_active))
        self.auto_focus_done=True
        if not permitted:return [dict(result='skipped',reason='foreground_changed_or_helper_dialog')]
        return [self.activate(eligible)]

    def close(self):
        self.display.close()
