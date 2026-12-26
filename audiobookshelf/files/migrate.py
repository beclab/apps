"""Copy legacy data as the application user. Never change ownership in place."""
import hashlib
import json
import os
import shutil
import stat
import uuid
from pathlib import Path


def inventory(path):
    # Record empty directories too. Never traverse symlinks into another volume.
    files = {}
    size = 0
    writable = True

    def walk(p):
        nonlocal size, writable
        st = p.lstat()
        mode = st.st_mode
        directory = stat.S_ISDIR(mode)
        if not directory and not stat.S_ISREG(mode):
            raise RuntimeError(f"Unexpected link or special file: {p}")
        writable &= st.st_uid == os.getuid() and os.access(p, os.W_OK | os.R_OK)
        size += max(st.st_size, 4096)
        if directory:
            files[str(p.relative_to(path))] = None
            for child in p.iterdir():
                walk(child)
        else:
            files[str(p.relative_to(path))] = (st.st_size, st.st_mtime_ns)

    walk(path)
    return files, size, writable


def digest(path, files):
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(os.fsencode(name) + b"\0")
        if files[name] is None:
            h.update(b"dir")
        else:
            with (path / name).open("rb") as f:
                h.update(hashlib.file_digest(f, "sha256").digest())
    return h.hexdigest()


def manifest(path, files):
    # Keep per-entry fingerprints so deleting old cache files can be distinguished
    # from new writes after a rollback. Never follow links to compute a digest.
    result = {}
    for name, info in files.items():
        if info is None:
            result[name] = None
        else:
            with (path / name).open("rb") as f:
                result[name] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


def write(p, s):
    temp = p.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    temp.write_text(s)
    temp.replace(p)


def migrate(root, legacy, marker, work):
    root.mkdir(exist_ok=True)
    work.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or work.is_symlink() or work.stat().st_uid != os.getuid():
        raise RuntimeError(f"Unexpected data or migration path: {root}, {work}")
    # Moving a legacy directory to another parent needs write permission on
    # that directory. A sibling rename only requires the prepared parent.
    journal, copy = work / "target", work / "copy"
    saved = root / (work.name + "-original")
    archive = work.name + "-backup-"
    if journal.is_symlink() or saved.is_symlink() or copy.is_symlink():
        raise RuntimeError(f"Unsafe migration files in {work}")
    if journal.exists():
        name = journal.read_text()
        if not name or name in (".", "..", work.name, saved.name, marker.name) or name.startswith(archive) or Path(name).name != name:
            raise RuntimeError("Invalid migration journal")
        target = root / name
        if saved.exists():
            if not os.path.lexists(target):
                saved.rename(target)
            elif copy.exists():
                raise RuntimeError(f"Conflicting writes at {target} and {saved}")
            else:
                saved.rename(root / (archive + uuid.uuid4().hex))
        journal.unlink()
    if saved.exists():
        raise RuntimeError(f"Unresolved migration at {saved}")
    if copy.is_dir():
        shutil.rmtree(copy)
    else:
        copy.unlink(missing_ok=True)

    def publish(source, dest, info):
        files, size, _ = info
        if shutil.disk_usage(work).free < size + 64 * 1024**2:
            raise RuntimeError(f"Free at least {size + 64 * 1024**2} bytes to migrate {source}")
        if source.is_dir():
            shutil.copytree(source, copy, symlinks=True, copy_function=shutil.copyfile)
            for folder, _, _ in os.walk(copy):
                os.chmod(folder, 0o700)
        else:
            shutil.copyfile(source, copy)
        if digest(source, files) != digest(copy, inventory(copy)[0]):
            raise RuntimeError(f"Copy verification failed for {source}")
        if source == dest and source.is_dir():
            write(journal, dest.name)
            dest.rename(saved)
            copy.rename(dest)
            saved.rename(root / (archive + uuid.uuid4().hex))
            journal.unlink()
        else:
            copy.replace(dest)

    def entries():
        return {p.name: p for p in root.iterdir() if p not in (marker, work, saved) and not p.name.startswith(archive)}

    record = work / "legacy"
    if legacy.is_symlink() or record.is_symlink() or marker.is_symlink():
        raise RuntimeError("Invalid legacy data path")
    old = list(legacy.iterdir()) if legacy.exists() else []
    files = inventory(legacy)[0] if old else {}
    current = manifest(legacy, files)
    snapshot = json.dumps(current, sort_keys=True)
    if record.exists():
        saved_state = record.read_text()
        if saved_state.startswith("{"):
            known = json.loads(saved_state)
        elif saved_state == ("empty" if not old else digest(legacy, files)):
            known = current
        else:
            raise RuntimeError(f"Cannot verify the previous cache. Compare {legacy} with {root}.")
        if any(name not in known or known[name] != value for name, value in current.items()):
            raise RuntimeError(f"Legacy data changed. Compare {legacy} with {root} before retrying.")
        if known != current:
            print(f"Old files removed from {legacy}. Keeping the active data.")
        if saved_state != snapshot:
            write(record, snapshot)
    else:
        if old and not (marker.exists() and entries()):
            # Only combine identical entries after an interrupted import.
            sources = {p.name: p for p in old}
            for name, p in entries().items():
                if name not in sources or digest(p, inventory(p)[0]) != digest(sources[name], inventory(sources[name])[0]):
                    raise RuntimeError(f"Conflicting current and legacy data at {p}")
            for p in old:
                if p.name in (marker.name, work.name, saved.name) or p.name.startswith(archive):
                    raise RuntimeError(f"Reserved legacy entry: {p}")
                if not os.path.lexists(root / p.name):
                    publish(p, root / p.name, inventory(p))
        write(record, snapshot)
    # Rollback can create more files as the previous UID even after migration.
    for path in entries().values():
        info = inventory(path)
        if not info[2]:
            publish(path, path, info)


os.umask(0o077)


base = Path("/app-data-root")
marker = base / ".audiobookshelf-layout-migration-v2.done"
if (base / "audiobookshelf").is_symlink():
    raise RuntimeError("Unexpected legacy data link")
for folder in ("config", "metadata"):
    migrate(base / folder, base / "audiobookshelf" / folder, marker, base / (".uid1000-" + folder))
if not marker.exists():
    write(marker, "completed")
