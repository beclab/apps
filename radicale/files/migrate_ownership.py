"""Migrate legacy ownership before Radicale opens its collections."""
import os
import shutil
import stat
import uuid
from pathlib import Path

BACKUP = ".old-owner-backup"


def remove_copy(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def copy_entry(source, dest):
    mode = source.lstat().st_mode
    if stat.S_ISLNK(mode):
        dest.symlink_to(os.readlink(source))
    elif stat.S_ISDIR(mode):
        dest.mkdir(mode=0o700)
        for child in source.iterdir():
            copy_entry(child, dest / child.name)
        shutil.copystat(source, dest)
        dest.chmod(stat.S_IMODE(mode) & 0o777 | 0o700)
    elif stat.S_ISREG(mode):
        shutil.copy2(source, dest)
        dest.chmod(stat.S_IMODE(mode) & 0o777 | 0o600)
    else:
        raise ValueError(f"Unsupported entry: {source}")


def space_needed(path):
    info = path.lstat()
    if stat.S_ISDIR(info.st_mode):
        return 4096 + sum(space_needed(child) for child in path.iterdir())
    return 4096 + (info.st_size if stat.S_ISREG(info.st_mode) else 0)


def migrate(root):
    # The journal and staged copy live on the same filesystem as the data.
    work = root / ".radicale-ownership-v1"
    work.mkdir(mode=0o700, exist_ok=True)
    if work.is_symlink() or work.stat().st_uid != os.getuid():
        raise RuntimeError(f"Unexpected migration directory: {work}")
    record, staged = work / "target", work / "copy"

    def recover():
        if not record.exists():
            return
        relative, backup_name = os.fsdecode(record.read_bytes()).split("\0")
        target = root / relative
        if (not target.is_relative_to(root) or ".." in Path(relative).parts
                or target.parent.resolve() != target.parent
                or backup_name != Path(backup_name).name
                or not backup_name.startswith(target.name + BACKUP)):
            raise ValueError(f"Invalid migration record: {record}")
        backup = target.with_name(backup_name)
        if not os.path.lexists(target):
            # Only a completed copy can reach this state. The original is at backup.
            if not backup.is_dir() or not staged.is_dir():
                raise RuntimeError(f"Incomplete migration of {target}; original expected at {backup}")
            staged.rename(target)
        else:
            # Interrupted while copying, or the new copy was already published.
            remove_copy(staged)
        record.unlink()

    def visit(path):
        if path.is_symlink():
            return
        if path.stat().st_uid == os.getuid():
            if path.is_dir():
                scan(path)
            return
        backup = path.with_name(path.name + BACKUP)
        if os.path.lexists(backup):
            backup = path.with_name(backup.name + "." + uuid.uuid4().hex)
        if shutil.disk_usage(root).free < space_needed(path) + 64 * 1024 * 1024:
            raise RuntimeError("Insufficient space for a working copy. Free space and retry.")
        pending = work / "pending"
        pending.write_bytes(os.fsencode(path.relative_to(root)) + b"\0" + os.fsencode(backup.name))
        pending.replace(record)
        try:
            copy_entry(path, staged)
            if path.is_dir():
                path.rename(backup)
            staged.replace(path)
            record.unlink()
        except OSError as exc:
            raise RuntimeError(f"Failed to migrate {path}: {exc}") from exc

    def scan(directory):
        for child in list(directory.iterdir()):
            if child != work and BACKUP not in child.name:
                visit(child)

    recover()
    scan(root)
    (work / "pending").unlink(missing_ok=True)
    work.rmdir()


if __name__ == "__main__":
    print(f"Collection migration UID={os.getuid()}", flush=True)
    root = Path("/data")
    migrate(root)
    (root / "collections").mkdir(exist_ok=True)
