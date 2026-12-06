# SPDX-License-Identifier: GPL-3.0-or-later
"""Keep five completed recordings; never delete active or unrecognized directories."""
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat

NAME=re.compile(r'^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_\d{6}_[a-f0-9]{8}$')


def prune_recordings(base, keep=5, protected=()):
    if keep<1:raise ValueError('Mindestens eine abgeschlossene Aufzeichnung behalten.')
    base=Path(base)
    result=dict(keep_completed=keep,removed=[],protected=[],errors=[])
    if not base.is_dir() or base.is_symlink():return result
    protected={Path(path).absolute() for path in protected}
    guard=os.open(base.parent/'.ge-wine-log-retention.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    try:
        fcntl.flock(guard,fcntl.LOCK_EX)
        candidates=[]
        for path in base.iterdir():
            if not NAME.fullmatch(path.name) or path.is_symlink():continue
            try:
                info=path.lstat();metadata_path=path/'session.json'
                if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.getuid() or metadata_path.is_symlink():continue
                if metadata_path.stat().st_size>1024*1024:continue
                data=json.loads(metadata_path.read_text())
                if not isinstance(data,dict):continue
                session=data.get('session','')
                if data.get('schema')!=1 or not isinstance(session,str) or not re.fullmatch(r'[a-f0-9]{32}',session) or not path.name.endswith(session[:8]):continue
                ended=data.get('ended')
                dedup=data.get('deduplication')
                if not isinstance(ended,str) or not isinstance(dedup,dict) or dedup.get('state')!='finished':continue
                stamp=datetime.fromisoformat(ended).timestamp()
                candidates.append((stamp,path))
            except (OSError,ValueError,TypeError):continue
        candidates.sort(key=lambda item:(item[0],item[1].name),reverse=True)
        older=candidates[keep:]
        if not older:return result
        from ge_wine_dedup import open_writers
        writers=open_writers(base)
        for _,path in older:
            if path.absolute() in protected:result['protected'].append(path.name);continue
            descriptor=None
            try:
                descriptor=os.open(path/'.dedup.lock',os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
                try:fcntl.flock(descriptor,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    result['protected'].append(path.name);continue
                busy=False
                for item in path.rglob('*'):
                    if item.is_symlink():continue
                    info=item.lstat()
                    if (info.st_dev,info.st_ino) in writers:busy=True;break
                if busy:result['protected'].append(path.name);continue
                shutil.rmtree(path)
                result['removed'].append(path.name)
            except OSError as error:result['errors'].append(dict(folder=path.name,error=str(error)))
            finally:
                if descriptor is not None:os.close(descriptor)
        return result
    finally:os.close(guard)
