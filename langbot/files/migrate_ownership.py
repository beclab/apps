"""Replace legacy root-owned entries before LangBot opens its data volumes."""
import filecmp
import os
import shutil
import stat
import uuid
from pathlib import Path

BACKUP = ".root-owned-backup"


def remove_copy(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def size(path):
    entry = path.lstat()
    if stat.S_ISDIR(entry.st_mode):
        return 4096 + sum(size(child) for child in path.iterdir())
    if not (stat.S_ISREG(entry.st_mode) or stat.S_ISLNK(entry.st_mode)):
        raise ValueError(f"Unsupported entry: {path}")
    return max(entry.st_size, 4096)


def copy_entry(source, dest):
    mode = source.lstat().st_mode
    if stat.S_ISLNK(mode):
        dest.symlink_to(os.readlink(source))
    elif stat.S_ISDIR(mode):
        dest.mkdir(mode=0o700)
        for child in source.iterdir():
            copy_entry(child, dest / child.name)
        dest.chmod(stat.S_IMODE(mode) & 0o777 | 0o700)
    elif stat.S_ISREG(mode):
        shutil.copyfile(source, dest)
        if not filecmp.cmp(source, dest, shallow=False):
            raise RuntimeError(f"Verification failed for {source}")
        shutil.copystat(source, dest)
        dest.chmod(stat.S_IMODE(mode) & 0o777 | 0o600)
    else:
        raise ValueError(f"Unsupported entry: {source}")


def migrate(root):
    # The journal and staged copy live on the same filesystem as the data.
    work = root / ".langbot-ownership-v1"
    work.mkdir(mode=0o700, exist_ok=True)
    if work.is_symlink() or work.stat().st_uid != os.getuid():
        raise RuntimeError(f"Unexpected migration directory: {work}")
    record, staged = work / "target", work / "copy"

    def recover():
        if not os.path.lexists(record):
            return
        if record.is_symlink() or not record.is_file():
            raise ValueError(f"Invalid migration record: {record}")
        relative, backup_name = os.fsdecode(record.read_bytes()).split("\0")
        target = root / relative
        if (not relative or Path(relative).is_absolute() or target == root or not target.is_relative_to(root) or ".." in Path(relative).parts
                or target.parent.resolve() != target.parent
                or backup_name != Path(backup_name).name
                or not backup_name.startswith(target.name + BACKUP)):
            raise ValueError(f"Invalid migration record: {record}")
        backup = target.with_name(backup_name)
        # If the copy still exists and the original was renamed, publication
        # did not happen. A rollback may have recreated the target meanwhile.
        if os.path.lexists(backup) and os.path.lexists(staged):
            if backup.is_symlink() or staged.is_symlink() or not backup.is_dir() or not staged.is_dir():
                raise RuntimeError(f"Unexpected copy or backup for {target}")
            if os.path.lexists(target):
                if target.is_symlink() or not target.is_dir() or any(target.iterdir()):
                    raise RuntimeError(
                        f"Conflicting data at {target} and {backup}. Save both directories, "
                        f"reconcile the files in {backup} and move {target} aside before retrying."
                    )
                target.rmdir()  # Fails safely if a writer has added files.
            backup.rename(target)
        elif not os.path.lexists(target):
            raise RuntimeError(f"Incomplete migration of {target}. Inspect {backup} before retrying.")
        # Either still copying, already published, or restored above. Re-scan
        # the live data instead of publishing an old snapshot.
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
        pending = work / "pending"
        if shutil.disk_usage(root).free < size(path) + 64 * 1024**2:
            raise RuntimeError(f"Insufficient free space to copy {path}. Free space and retry.")
        pending.unlink(missing_ok=True)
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
    remove_copy(staged)
    scan(root)
    (work / "pending").unlink(missing_ok=True)
    work.rmdir()


if __name__ == "__main__":
    for volume in (Path("/app/data"), Path("/app/plugins")):
        migrate(volume)
    Path("/app/data/.cache/uv").mkdir(parents=True, exist_ok=True)
