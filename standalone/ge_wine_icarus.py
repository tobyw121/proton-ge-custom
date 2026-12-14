# SPDX-License-Identifier: GPL-3.0-or-later
"""Conservative Icarus loader policy and read-only prefix health checks."""
from pathlib import Path
import struct

VC_VERBS=('vcrun2008','vcrun2010','vcrun2012','vcrun2013','vcrun2015')


def native_shader_override(environment):
    groups=[]
    for group in environment.get('WINEDLLOVERRIDES','').split(';'):
        names,separator,mode=group.partition('=')
        if not separator:
            if group.strip():groups.append(group)
            continue
        names=[name.strip() for name in names.split(',')
               if name.strip().lower().removesuffix('.dll')!='d3dcompiler_43']
        if names:groups.append(','.join(names)+'='+mode)
    groups.append('d3dcompiler_43=n,b')
    environment['WINEDLLOVERRIDES']=';'.join(groups)


def check_prefix(prefix):
    prefix=Path(prefix).expanduser().absolute()
    layout=prefix/'pfx' if (prefix/'pfx/drive_c').is_dir() else prefix
    installed=set()
    for path in {prefix/'winetricks.log',layout/'winetricks.log'}:
        try:installed.update(path.read_text().splitlines())
        except FileNotFoundError:pass
    missing=[verb for verb in VC_VERBS if verb not in installed and not
             (verb=='vcrun2015' and installed.intersection({'vcrun2017','vcrun2019','vcrun2022'}))]
    compilers={}
    for directory in ('system32','syswow64'):
        path=layout/'drive_c/windows'/directory/'d3dcompiler_43.dll'
        expected=0x8664 if directory=='system32' else 0x14c
        status=dict(path=str(path),native=False,machine=None,expected_machine=hex(expected),architecture_ok=False)
        try:
            with path.open('rb') as source:data=source.read(4096)
            offset=struct.unpack_from('<I',data,60)[0] if len(data)>=64 else len(data)
            valid=data.startswith(b'MZ') and data[offset:offset+4]==b'PE\0\0'
            if valid and len(data)>=offset+6:status['machine']=hex(struct.unpack_from('<H',data,offset+4)[0])
            status['architecture_ok']=status['machine']==status['expected_machine']
            status['native']=valid and b'Wine builtin DLL' not in data
        except FileNotFoundError:status['error']='missing'
        except OSError:status['error']='unreadable'
        compilers[directory]=status
    return dict(prefix=str(prefix),wine_layout=str(layout),missing_vc_verbs=missing,
                shader_compilers=compilers,ready=not missing and all(row['native'] and row['architecture_ok'] for row in compilers.values()),
                coverage='file/PE and winetricks checks only; does not validate game, Vulkan driver or GameGuard support')
