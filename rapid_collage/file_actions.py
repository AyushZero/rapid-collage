"""Explicit, user-triggered operations on excluded source files."""
import os
import shutil
from pathlib import Path
from .model import Item, PHOTOS, VIDEOS
from .media import probe

def path_key(path):
    return os.path.normcase(str(Path(path).resolve()))

def selected_media(paths, existing=()):
    """Append supported files in picker order, skipping existing source paths."""
    seen = {path_key(i.path) for i in existing}
    items = []
    for path in paths:
        source = Path(path)
        key = path_key(source)
        if key in seen or not source.is_file() or source.suffix.lower() not in PHOTOS | VIDEOS:
            continue
        seen.add(key)
        item = Item(str(source.resolve()), 'photo' if source.suffix.lower() in PHOTOS else 'video')
        if item.kind == 'video':
            try:
                item.width,item.height,item.duration,_ = probe(item.path)
            except Exception as exc:
                item.error = str(exc)
        items.append(item)
    return items

def move_without_overwrite(source, folder):
    """Exclusive destination creation also handles same basenames across folders."""
    source,folder = Path(source),Path(folder).resolve()
    if source.parent.resolve() == folder:
        raise ValueError('File is already in the selected folder')
    if source.is_symlink():
        raise ValueError('Symbolic links must be managed outside the editor')
    folder.mkdir(parents=True,exist_ok=True)
    count = 0
    while True:
        target = folder / (source.name if count == 0 else f'{source.stem}_{count}{source.suffix}')
        try:
            output = target.open('xb')
            break
        except FileExistsError:
            count += 1
    try:
        with output, source.open('rb') as original:
            shutil.copyfileobj(original,output,1024*1024)
            output.flush()
            os.fsync(output.fileno())
        shutil.copystat(source,target)
        source.unlink()
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return str(target)

def manage_excluded(project, action, folder=None, checkpoint=lambda:None, recycle=None):
    """Mutate a project snapshot only for successful operations; report per-file errors."""
    if action not in ('move','recycle'):
        raise ValueError('Unknown excluded-media action')
    if action == 'move' and not folder:
        raise ValueError('Choose a destination folder')
    if action == 'recycle' and recycle is None:
        from send2trash import send2trash
        recycle = send2trash
    groups = {}
    for item in project.items:
        if item.excluded:
            groups.setdefault(path_key(item.path),[]).append(item)
    protected = {path_key(i.path) for i in project.items if not i.excluded}
    if project.music:
        protected.add(path_key(project.music))
    completed, failures = 0, []
    for key,items in groups.items():
        source = Path(items[0].path)
        try:
            if key in protected:
                raise ValueError('Source is also used by included media or background music')
            if source.is_symlink() or not source.is_file():
                raise ValueError('Source is missing or is a symbolic link')
            if action == 'move':
                target = move_without_overwrite(source,folder)
                for item in items:
                    item.path = target
            else:
                recycle(str(source))
                ids = {i.id for i in items}
                project.items = [i for i in project.items if i.id not in ids]
                if project.current in ids:
                    project.current = project.items[0].id if project.items else ''
            completed += 1
        except Exception as exc:
            failures.append(f'{source}: {exc}')
            continue
        # Stop further filesystem changes if persistence fails; keep the mutated
        # snapshot so the UI can still recover the paths already changed.
        try:
            checkpoint()
        except Exception as exc:
            failures.append(f'Project save failed after {source}: {exc}. No further files were changed.')
            break
    return completed,failures
