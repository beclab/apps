{{- define "fireflyiii.migrateStorage" -}}
import fcntl, filecmp, hashlib, os, shutil, stat, sys
from pathlib import Path

os.umask(0o007)
root, cache = Path("/new-data"), Path("/old-data")
marker = root / ".migration_from_appcache_done"
work = root / ".firefly-storage-migration"
upload = root / "upload"
lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
fcntl.flock(lock, fcntl.LOCK_EX)

def check(ok, reason):
    if not ok:
        sys.exit("[storage] " + reason + ". Keep both copies and follow RECOVERY.md.")

def directory(path):
    check(stat.S_ISDIR(path.lstat().st_mode), "Expected directory " + path.name)
    return any(path.iterdir())

def php_access(folder):
    # PHP is UID 33, GID 1000. Never change a PHP-owned file as another user.
    for path in folder.iterdir():
        m = path.lstat()
        is_dir = stat.S_ISDIR(m.st_mode)
        check(is_dir or stat.S_ISREG(m.st_mode), "Invalid upload entry")
        if m.st_uid == os.getuid() and m.st_gid == os.getgid():
            needed = 0o070 if is_dir else 0o060
            if m.st_mode & needed != needed:
                path.chmod(stat.S_IMODE(m.st_mode) | needed)
        else:
            bits = m.st_mode >> (6 if m.st_uid == 33 else 3 if m.st_gid == 1000 else 0)
            check((bits & 7) == 7 if is_dir else bits & 4, "PHP cannot access upload")
        if is_dir:
            php_access(path)

def measure(folder):
    total = 4096
    for entry in folder.iterdir():
        m = entry.lstat()
        if stat.S_ISDIR(m.st_mode):
            total += measure(entry)
        else:
            check(stat.S_ISREG(m.st_mode), "Invalid legacy entry")
            total += m.st_size + 4096
    return total

def compare(source, target):
    check(os.path.lexists(source) and os.path.lexists(target), "Missing file in partial import")
    mode = source.lstat().st_mode
    if stat.S_ISDIR(mode):
        directory(target)
        check(set(os.listdir(source)) == set(os.listdir(target)), "Directory conflict")
        for child in source.iterdir():
            compare(child, target / child.name)
    else:
        check(stat.S_ISREG(mode) and stat.S_ISREG(target.lstat().st_mode)
              and filecmp.cmp(source, target, shallow=False), "Conflicting receipt")

directory(upload)
upload.chmod(stat.S_IMODE(upload.stat().st_mode) | 0o070)
check(not os.path.lexists(marker) or stat.S_ISREG(marker.lstat().st_mode), "Invalid marker")
previous = marker.read_text() if marker.exists() else ""
prefix = "cache-v1 "
# Only scan metadata on normal boots. Never merge a second writer into live Data.
def cache_state():
    digest = hashlib.sha256()
    newest = 0
    def visit(folder):
        nonlocal newest
        for path in sorted(folder.iterdir()):
            m = path.lstat()
            if stat.S_ISDIR(m.st_mode):
                visit(path)
            else:
                check(stat.S_ISREG(m.st_mode), "Unexpected legacy file type")
                digest.update(os.fsencode(path.relative_to(cache)) + b"\0")
                digest.update(f"{m.st_size}:{m.st_mtime_ns}:{m.st_ctime_ns}\n".encode())
                newest = max(newest, m.st_mtime_ns, m.st_ctime_ns)
    for name in ["upload"]:
        folder = cache / name
        if os.path.lexists(folder):
            directory(folder)
            visit(folder)
    return digest.hexdigest(), newest

fingerprint, newest = cache_state()
if (marker.exists() and not previous.startswith("skipped existing dest")) and newest:
    # For pre-fingerprint installations use the previous migration's timestamp.
    matches = (previous.strip() == prefix + fingerprint if previous.startswith(prefix)
               else marker.exists() and not previous.startswith("fresh install")
               and newest <= marker.stat().st_mtime_ns)
    check(matches, "Legacy Cache changed after migration")

def record_cache():
    check(cache_state()[0] == fingerprint, "Cache changed during migration")
    temp_marker = work / "complete"
    temp_marker.unlink(missing_ok=True)
    with temp_marker.open("x") as out:
        out.write(prefix + fingerprint + "\n")
    temp_marker.replace(marker)


work.mkdir(mode=0o700, exist_ok=True)
directory(work)
check(work.stat().st_uid == os.getuid(), "Invalid staging owner")
owner, copied, files = (work / key for key in ("owner", "copied", "files"))
pending = os.path.lexists(owner)
if pending:
    check(stat.S_ISREG(owner.lstat().st_mode) and owner.read_text().strip() == "firefly-storage-v1",
          "Invalid staging marker")
else:
    check(set(os.listdir(work)) <= {"complete"}, "Unexpected staging files")
if not marker.exists() or previous.startswith("skipped existing dest"):
    entries = [p for p in root.iterdir() if p not in (work, marker, upload)] + list(upload.iterdir())
    if directory(cache):
        check(not entries or pending, "Both Cache and Data have files")
        for entry in entries:
            compare(cache / entry.relative_to(root), entry)
        for key in (marker.name, work.name):
            check(not os.path.lexists(cache / key), "Reserved Cache entry")
        if not pending:
            temp = work / "complete"
            temp.unlink(missing_ok=True)
            with temp.open("x") as out:
                out.write("firefly-storage-v1\n")
            temp.replace(owner)
        # Never trust an unpublished copy after a rollback.
        if os.path.lexists(files):
            directory(files)
            shutil.rmtree(files)
        copied.unlink(missing_ok=True)
        size = measure(cache)
        check(shutil.disk_usage(root).free >= size + max(size // 10, 64 << 20), "Insufficient disk space")
        try:
            shutil.copytree(cache, files, symlinks=True, copy_function=shutil.copyfile)
            compare(cache, files)
            # copytree preserves source directory modes. Enable staging writes.
            for folder, _, _ in os.walk(files):
                os.chmod(folder, 0o770)
            if (files / "upload").exists():
                php_access(files / "upload")
            copied.touch(exist_ok=False)
        except BaseException:
            shutil.rmtree(files, ignore_errors=True)
            raise
        for folder in [files / "upload", files]:
            if not folder.exists():
                continue
            for child in folder.iterdir():
                if child == files / "upload":
                    continue
                target = root / child.relative_to(files)
                if os.path.lexists(target):
                    compare(child, target)
                else:
                    child.rename(target)
    else:
        check(not pending, "Missing migration source")
php_access(upload)
if previous.strip() != prefix + fingerprint:
    record_cache()
if os.path.lexists(files):
    check(pending or owner.is_file(), "Orphaned files")
    directory(files)
    shutil.rmtree(files)
copied.unlink(missing_ok=True)
owner.unlink(missing_ok=True)
work.rmdir()
{{- end -}}
