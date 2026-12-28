"""Repair readable legacy media in the smallest replaceable units."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile


root = Path("/private")
data = root / "data"
device = root.stat().st_dev
os.umask(0o077)


class Unsupported(Exception):
    pass


def kind(path):
    info = path.lstat()
    if info.st_dev != device or info.st_uid not in (0, os.getuid()):
        raise Unsupported(path)
    if stat.S_ISDIR(info.st_mode) and os.access(path, os.R_OK | os.X_OK):
        return True
    if stat.S_ISREG(info.st_mode) and os.access(path, os.R_OK):
        return False
    raise Unsupported(path)


def candidates(folder):
    for p in list(folder.iterdir()):
        if p.name.startswith(".komga-media-"):
            continue
        try:
            directory = kind(p)
            if p.lstat().st_uid == 0:
                # A non-writable parent cannot have individual children replaced.
                yield p
            elif directory and os.access(p, os.W_OK):
                yield from candidates(p)
        except (Unsupported, PermissionError) as error:
            print("Leaving inaccessible or special entry unchanged:", error, flush=True)


def inventory(path):
    result = {}

    def visit(p):
        directory = kind(p)
        s = p.lstat()
        result[p] = (s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        if directory:
            for entry in p.iterdir():
                visit(entry)

    visit(path)
    return result


def digest(path):
    with open(path, "rb") as src:
        return hashlib.file_digest(src, "sha256").digest()


def copy_file(src, dst):
    if kind(Path(src)):
        raise Unsupported(src)
    # Materialize hard links without changing their other names or owners.
    shutil.copyfile(src, dst)
    if digest(src) != digest(dst):
        raise RuntimeError("Media verification failed")
    shutil.copystat(src, dst)


def recover():
    # The payload inode changes at the instant of RENAME_EXCHANGE. Even
    # SIGKILL before removing the receipt must never delete an original.
    for work in root.glob(".komga-media-*"):
        marker = work / "pending.json"
        if work.is_symlink() or not marker.is_file() or marker.is_symlink():
            continue
        record = json.loads(marker.read_bytes())
        relative = Path(record["payload"])
        if relative.is_absolute() or ".." in relative.parts or relative.name != work.name or relative.parts[0] != "data":
            raise RuntimeError("Invalid migration receipt")
        payload = root / relative
        if payload.resolve() != payload or payload.parent == root:
            raise RuntimeError("Unsafe migration path")
        if payload.exists() and payload.lstat().st_ino == record["staging_inode"]:
            if payload.lstat().st_uid != os.getuid() or payload.is_symlink():
                raise RuntimeError("Unexpected migration staging owner")
            if payload.is_dir():
                # copytree can restore read-only directory modes before a crash.
                # Only change verified staging directories, never files or links.
                for _, _, _, fd in os.fwalk(payload, follow_symlinks=False):
                    info = os.fstat(fd)
                    if info.st_uid != os.getuid() or info.st_dev != device:
                        raise RuntimeError("Unexpected staging directory")
                    if not info.st_mode & stat.S_IWUSR:
                        os.fchmod(fd, stat.S_IMODE(info.st_mode) | stat.S_IWUSR)
                shutil.rmtree(payload)
            else:
                payload.unlink()
            shutil.rmtree(work)
        else:
            marker.unlink()


def migrate(path):
    before = inventory(path)
    required = sum(item[1] + 4096 for item in before.values())
    if shutil.disk_usage(root).free < required:
        raise RuntimeError("Not enough free space for verified media migration")
    work = Path(tempfile.mkdtemp(prefix=".komga-media-", dir=root))
    payload = path.parent / work.name
    marker = work / "pending.json"
    try:
        directory = kind(path)
        if directory:
            payload.mkdir()
        else:
            payload.touch(exist_ok=False)
        (work / "original-path.txt").write_bytes(os.fsencode(path.relative_to(root)))
        receipt = work / "receipt.tmp"
        receipt.write_text(json.dumps({
            "staging_inode": payload.lstat().st_ino,
            "payload": str(payload.relative_to(root)),
        }))
        receipt.replace(marker)
        if directory:
            shutil.copytree(path, payload, copy_function=copy_file, dirs_exist_ok=True)
        else:
            copy_file(path, payload)
        if inventory(path) != before:
            raise RuntimeError("Private media changed while copying")
    except Exception:
        if marker.exists():
            recover()
        raise

    # Both names remain valid on either side of the atomic exchange.
    if exchange(-100, os.fsencode(path), -100, os.fsencode(payload), 2):
        error = ctypes.get_errno()
        if marker.exists():
            recover()
        raise OSError(error, os.strerror(error))
    marker.unlink()
    print("Verified media migrated. Original retained in", payload, flush=True)


exchange = ctypes.CDLL(None, use_errno=True).renameat2
exchange.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
if not data.exists() and not data.is_symlink():
    data.mkdir()
if data.is_symlink() or not data.is_dir() or data.stat().st_dev != device:
    raise RuntimeError("Invalid private media directory")
recover()
for entry in candidates(data):
    try:
        migrate(entry)
    except (Unsupported, PermissionError) as error:
        print("Leaving legacy subtree unchanged:", entry, error, flush=True)
