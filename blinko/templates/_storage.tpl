{{- define "blinko.prepareStorage" -}}
# The platform creates empty subPath directories before this container starts.
import fcntl, filecmp, os, shutil, stat, sys, tempfile
from pathlib import Path

os.umask(0o077)
root = Path("/new-data")
work = root / ".blinko-uid1000-v2"
lock = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
fcntl.flock(lock, fcntl.LOCK_EX)

def check(ok, message):
    if not ok:
        sys.exit("[storage] " + message + ". Original data retained; contact support before retrying.")

def directory(path):
    check(not path.is_symlink() and path.is_dir(), "Expected a directory: " + path.name)
    return any(path.iterdir())

def inspect(folder):
    size, writable = 4096, os.access(folder, os.R_OK | os.W_OK | os.X_OK)
    for path in folder.iterdir():
        meta = path.lstat()
        if stat.S_ISDIR(meta.st_mode):
            child_size, child_ok = inspect(path)
            writable &= child_ok
            size += child_size
        else:
            check(stat.S_ISREG(meta.st_mode), "Unsupported link or special file in " + folder.name)
            size += meta.st_size + 4096
        writable &= os.access(path, os.R_OK | os.W_OK)
    return size, writable

def stage(src, dst):
    dst.mkdir(mode=0o700)
    for item in src.iterdir():
        target = dst / item.name
        mode = item.lstat().st_mode
        if stat.S_ISDIR(mode):
            stage(item, target)
        else:
            check(stat.S_ISREG(mode), "Unexpected entry in " + src.name)
            shutil.copyfile(item, target, follow_symlinks=False)
            check(not target.is_symlink() and filecmp.cmp(item, target, shallow=False),
                  "Could not verify copy in " + src.name)
            target.chmod(0o700 if mode & 0o111 else 0o600)

def same_tree(left, right):
    # Both trees have passed inspect(). Compare bytes even for same-size edits.
    if set(os.listdir(left)) != set(os.listdir(right)):
        return False
    for item in left.iterdir():
        other = right / item.name
        if item.is_dir() != other.is_dir():
            return False
        if item.is_dir():
            if not same_tree(item, other):
                return False
        elif not filecmp.cmp(item, other, shallow=False):
            return False
    return True

work.mkdir(mode=0o700, exist_ok=True)
meta = work.lstat()
check(stat.S_ISDIR(meta.st_mode) and meta.st_uid == os.getuid() and not meta.st_mode & 0o077,
      "Unsafe migration directory")
done = work / "done"
check(not os.path.lexists(done) or stat.S_ISREG(done.lstat().st_mode), "Invalid completion marker")
# A completed import does not guarantee that files created on rollback are writable.

for name in ['data']:
    dest = root / name
    ready, saved = work / (name + ".ready"), work / (name + ".original")
    temp = work / (name + ".partial")
    populated = directory(dest) if os.path.lexists(dest) else False
    pending = os.path.lexists(ready)
    if os.path.lexists(saved) and not pending:
        # Previous copy was published. Reserve its backup before another repair.
        check(directory(saved), "Empty original for " + name)
        check(populated or done.exists(), "Incomplete restore for " + name)
        if not populated or inspect(dest)[1]:
            continue
        archive = Path(tempfile.mkdtemp(prefix="rollback-", dir=work))
        saved.rename(archive / saved.name)
    if os.path.lexists(saved):
        check(directory(saved), "Empty original for " + name)
        # The source was renamed before the crash. Never replace a new live tree.
        check(not populated and directory(ready), "Conflicting restore for " + name)
        inspect(saved)
        check(inspect(ready)[1] and same_tree(saved, ready), "Staged copy differs from original for " + name)
    else:
        source = dest
        if source == dest and not populated:
            check(not pending, "Missing source for " + name)
            continue
        size, writable = inspect(source)
        if pending:
            # Rollback may have changed the source after the previous copy.
            check(directory(ready), "Invalid staged copy for " + name)
            shutil.rmtree(ready)
        if source == dest and writable:
            continue
        check(not temp.is_symlink(), "Invalid staging directory")
        if temp.exists():
            shutil.rmtree(temp)
        check(shutil.disk_usage(work).free >= size + max(size // 10, 64 << 20),
              "Not enough space for " + name)
        print("[storage] staging", name, flush=True)
        try:
            stage(source, temp)
            check(inspect(temp) == (size, True) and same_tree(source, temp), "Incomplete copy for " + name)
            temp.rename(ready)
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise
    check(directory(ready), "Empty staged copy")
    if populated:
        check(not os.path.lexists(saved), "Conflicting destination for " + name)
        dest.rename(saved)
    ready.replace(dest)
    print("[storage] published", name, flush=True)
if not done.exists():
    done.touch(exist_ok=False)
{{- end -}}
