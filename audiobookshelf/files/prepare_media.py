"""Best-effort media repair, after mandatory settings and metadata migration."""
import ctypes
import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import uuid

MEDIA_ROOTS = (Path("/home"), Path("/external"))
JOURNAL = base / ".uid1000-media.json"


def catalog(db):
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        for folder, item, files, kind in conn.execute("""
            SELECT f.path, i.path, i.libraryFiles, i.mediaType
            FROM libraryItems AS i JOIN libraryFolders AS f
            ON f.id=i.libraryFolderId AND f.libraryId=i.libraryId
            WHERE i.isMissing=0 AND i.mediaType IN ('book','podcast')
        """):
            library, media = Path(folder), Path(item)
            if ".." in media.parts or not media.is_relative_to(library):
                continue
            # A subscription can have a directory but no downloaded episodes yet.
            if kind == "podcast":
                yield library, media, True
            for file in json.loads(files or "[]"):
                name = file.get("metadata", {}).get("path")
                if not name:
                    continue
                path = Path(name)
                if ".." not in path.parts and path.is_relative_to(media):
                    yield library, path, False


def mount_for(path):
    if any(part.startswith(".") for part in path.parts):
        return None
    return next((p for p in MEDIA_ROOTS if path.is_relative_to(p)), None)


def blocked_parent(library, directory):
    mount = mount_for(directory)
    if not mount or not library.is_relative_to(mount):
        return
    path = mount
    for part in directory.relative_to(mount).parts:
        path /= part
        st = path.lstat()
        if not stat.S_ISDIR(st.st_mode):
            return
        if not os.access(path, os.W_OK | os.X_OK):
            if st.st_uid == 0 and path.is_relative_to(library):
                return path
            print(f"Cannot prepare media folder {path}. Check access to the library.")
            return


def rename(source, dest, flags):
    libc = ctypes.CDLL(None, use_errno=True)
    if not hasattr(libc, "renameat2"):
        raise ValueError("atomic rename is unavailable")
    if libc.renameat2(-100, os.fsencode(source), -100, os.fsencode(dest), flags):
        raise OSError(ctypes.get_errno(), "Cannot rename media folders")


def identity(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or os.path.ismount(path):
        raise ValueError("not a plain directory")
    return [st.st_dev, st.st_ino, st.st_uid]


def finish_pending():
    # Before RENAME_EXCHANGE the sibling is expendable. Afterwards it holds
    # the original. Never infer which one survived from a name alone.
    if JOURNAL.is_symlink():
        raise ValueError("invalid media journal")
    if not JOURNAL.exists():
        return
    path, key, original, staged = json.loads(JOURNAL.read_text())
    folder = Path(path)
    mount = mount_for(folder)
    if (not mount or folder == mount or folder.resolve(strict=True) != folder
            or uuid.UUID(key).hex != key or original[-1] != 0 or staged[-1] != os.getuid()):
        raise ValueError("invalid media journal")
    pending = folder.with_name(".abs-pending-" + key)
    backup = folder.with_name(".abs-original-" + key)
    live = identity(folder)
    if live == original:
        if os.path.lexists(pending):
            if identity(pending) != staged or not shutil.rmtree.avoids_symlink_attacks:
                raise ValueError("unrecognized staging directory")
            shutil.rmtree(pending)
            print(f"Removed incomplete media copy for {folder}")
    elif live == staged:
        if os.path.lexists(pending):
            if identity(pending) != original:
                raise ValueError("unrecognized original directory")
            rename(pending, backup, 1)  # RENAME_NOREPLACE
        if identity(backup) != original:
            raise ValueError("cannot verify the original directory")
        print(f"Prepared {folder}. Original media retained at {backup}")
    else:
        raise ValueError("media changed since the previous copy")
    JOURNAL.unlink()


def repair(folder, known, subscriptions):
    if not os.access(folder.parent, os.W_OK | os.X_OK):
        raise ValueError("parent is not writable")
    original = identity(folder)
    if original[2] != 0:
        raise ValueError("media folder owner changed")
    files, size, _ = inventory(folder)
    paths = {folder / k for k, v in files.items() if v is not None}
    if not (paths or subscriptions) or not paths.issubset(known):
        raise ValueError("contains files outside the catalog")
    parents = subscriptions | {d for p in paths | subscriptions for d in p.parents}
    for name, info in files.items():
        path = folder / name
        st = path.lstat()
        if (st.st_uid != 0 or st.st_dev != original[0] or
                (info is None and path not in parents) or (info is not None and st.st_nlink != 1)):
            raise ValueError("mixed ownership, untracked directories or linked media")
    if shutil.disk_usage(folder.parent).free < size + 64 * 1024**2:
        raise ValueError("insufficient media space; free space and restart to retry")

    key = uuid.uuid4().hex
    copy = folder.with_name(".abs-pending-" + key)
    copy.mkdir(mode=0o700)
    try:
        staged = identity(copy)
        write(JOURNAL, json.dumps([str(folder), key, original, staged]))
    except OSError:
        copy.rmdir()
        raise
    try:
        # inventory visits parents first. Keep partial copies private and removable.
        for name, info in files.items():
            if info is None:
                if name != ".":
                    (copy / name).mkdir(mode=0o700)
            else:
                shutil.copyfile(folder / name, copy / name, follow_symlinks=False)
                if not stat.S_ISREG((copy / name).lstat().st_mode):
                    raise ValueError("file changed during migration")
                st = (folder / name).lstat()
                os.utime(copy / name, ns=(st.st_atime_ns, st.st_mtime_ns), follow_symlinks=False)
            # Preserve existing read access. Add only the owner's write/traverse bits.
            mode = (folder / name).lstat().st_mode & 0o777
            (copy / name).chmod(mode | (0o700 if info is None else 0o600))
        if (inventory(folder)[0] != files or
                digest(folder, files) != digest(copy, inventory(copy)[0]) or
                inventory(folder)[0] != files or identity(folder) != original or identity(copy) != staged):
            raise ValueError("media changed while copying")
        rename(folder, copy, 2)  # RENAME_EXCHANGE
    finally:
        finish_pending()


def prepare_media(db):
    finish_pending()
    if not db.is_file() or db.is_symlink():
        return
    selected = {}
    for library, path, directory in catalog(db):
        try:
            folder = blocked_parent(library, path if directory else path.parent)
        except FileNotFoundError:
            continue
        except OSError as exc:
            print(f"Cannot inspect media directory: {exc}")
            continue
        if folder:
            known, subscriptions = selected.setdefault(folder, (set(), set()))
            (subscriptions if directory else known).add(path)
    for folder, (known, subscriptions) in selected.items():
        try:
            repair(folder, known, subscriptions)
        except (ValueError, OSError, RuntimeError) as exc:
            print(f"Warning: skipped {folder}: {exc}. Check access before editing media.")
            if os.path.lexists(JOURNAL):
                print("Unresolved media copy. Preserve both folders and check the media journal.")
                return


try:
    prepare_media(base / "config" / "absdatabase.sqlite")
except sqlite3.Error as exc:
    print(f"Warning: media repair deferred ({exc}). Let Audiobookshelf open the database, then restart.")
except (OSError, ValueError, TypeError, AttributeError, IndexError, RuntimeError) as exc:
    print(f"Warning: media repair skipped ({exc}). Check the catalog and media journal before retrying.")
