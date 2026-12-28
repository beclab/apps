"""Preserve ntfy's cache across the transition to UID 1000."""
from contextlib import closing
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time

os.umask(0o077)
root = Path("/transfer")
live = root / "current"
old = Path("/legacy/cache.db")
stage = root / "export"
exporting = sys.argv[1] == "export"


def require(ok, message):
    if not ok:
        sys.exit(message)


def active(db):
    rows = db.execute(
        "SELECT mid, attachment_size, attachment_expires FROM messages "
        "WHERE attachment_expires > ? AND attachment_deleted = 0", (int(time.time()),)
    )
    result = {}
    for mid, size, expires in rows:
        require(re.fullmatch(r"[a-zA-Z0-9]{12}", mid) and mid not in result and size >= 0,
                "Invalid local attachment record")
        result[mid] = (size, expires)
    return result


def checksum(path):
    with path.open("rb") as inp:
        return hashlib.file_digest(inp, "sha256").hexdigest()


def atomic_json(path, value):
    scratch = path.with_suffix(".partial")
    scratch.unlink(missing_ok=True)
    with scratch.open("x") as out:
        json.dump(value, out)
        out.flush()
        os.fsync(out.fileno())
    scratch.replace(path)


def download(mid, size, expires):
    # A completed file and its receipt survive a failed Hook. Never request
    # external URLs from messages, or follow redirects.
    path = stage / mid
    receipt = stage / (mid + ".json")
    require(not path.is_symlink() and not receipt.is_symlink(), "Unexpected export link")
    if receipt.is_file() and path.is_file() and path.stat().st_size == size:
        previous = json.loads(receipt.read_bytes())
        if previous == [size, expires, checksum(path)]:
            return previous

    while time.time() < expires:
        conn = http.client.HTTPConnection("ntfy", PORT, timeout=15)
        try:
            conn.request("GET", "/file/" + mid)
            response = conn.getresponse()
            if response.status == 429:
                wait = response.getheader("Retry-After", "5")
                delay = max(1, int(wait)) if wait.isdecimal() else 5
                require(time.monotonic() + delay < deadline,
                        "Rate limit reached. Verified attachments retained. Retry with the old service running.")
                conn.close()
                time.sleep(delay)
                continue
            require(response.status == 200,
                    "Attachment unavailable. Resume the old server and pause publishing before upgrading.")
            scratch = stage / "download.partial"
            scratch.unlink(missing_ok=True)
            with scratch.open("xb") as out:
                digest = hashlib.sha256()
                remaining = size
                while chunk := response.read(min(remaining + 1, 65536)):
                    remaining -= len(chunk)
                    require(remaining >= 0, "Attachment exceeds recorded size")
                    out.write(chunk)
                    digest.update(chunk)
                require(remaining == 0, "Incomplete attachment")
            require(checksum(scratch) == digest.hexdigest(), "Export checksum mismatch")
            scratch.replace(path)
            record = [size, expires, digest.hexdigest()]
            atomic_json(receipt, record)
            return record
        except (OSError, http.client.HTTPException):
            sys.exit("Cannot contact the previous ntfy server. Resume it before upgrading. Verified exports retained.")
        finally:
            conn.close()


require(not live.is_symlink() and not stage.is_symlink() and not old.is_symlink(), "Unexpected cache link")
def legacy_version():
    return {path.name: checksum(path) for path in (old, old.with_name("cache.db-wal")) if path.is_file()}


if live.exists():
    require((live / ".ready").is_file(), "Unknown target cache, refusing to overwrite it")
    if exporting:
        stamp = live / ".legacy-version"
        if stamp.is_file():
            require(json.loads(stamp.read_bytes()) == legacy_version(),
                    "The previous cache changed after migration. Back up both caches and reconcile them before upgrading.")
    sys.exit(0)

if exporting:
    if not old.exists():
        sys.exit(0)
    deadline = time.monotonic() + 210
    stage.mkdir(exist_ok=True)
    index = stage / "index.json"
    require(not index.is_symlink(), "Unexpected index link")
    manifest = json.loads(index.read_bytes()) if index.exists() else {}
    # Import receipts from earlier releases. Publish a new index only after
    # verifying every active file, leaving the last complete export usable.
    for mid, record in manifest.items():
        require(re.fullmatch(r"[a-zA-Z0-9]{12}", mid), "Invalid attachment ID")
        receipt = stage / (mid + ".json")
        if not receipt.exists():
            atomic_json(receipt, record)
    for _ in range(3):
        with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as db:
            files = active(db)
        result = {}
        for mid, (size, expires) in files.items():
            record = download(mid, size, expires)
            if record:
                result[mid] = record
        with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as db:
            if all(result.get(mid, [])[:2] == list(row) for mid, row in active(db).items()):
                atomic_json(index, result)
                print("Exported", len(result), "attachments")
                sys.exit(0)
    sys.exit("Attachments keep changing. Pause publishing and retry.")

# Recreate stops the legacy writer before the init container runs. Take the
# SQLite snapshot here, then check the final list against the staged files.
tmp = root / "building"
require(not tmp.is_symlink(), "Unexpected staging link")
if tmp.exists():
    shutil.rmtree(tmp)
tmp.mkdir()
dest = tmp / "attachments"
dest.mkdir()
if old.exists():
    with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as source, closing(sqlite3.connect(tmp / "cache.db")) as target:
        source.backup(target)
        require(target.execute("PRAGMA quick_check").fetchall() == [("ok",)], "Invalid database copy")
        files = active(target)
    if files:
        index = stage / "index.json"
        require(index.is_file() and not index.is_symlink(), "No attachment export. Resume the previous version before upgrading.")
        manifest = json.loads(index.read_text())
        for mid, (size, expires) in files.items():
            record = manifest.get(mid)
            require(record and record[:2] == [size, expires], "Attachments changed. Restore the previous version and retry without publishing.")
            path = stage / mid
            require(not path.is_symlink() and path.is_file() and path.stat().st_size == size, "Invalid staged attachment")
            with path.open("rb") as inp:
                require(hashlib.file_digest(inp, "sha256").hexdigest() == record[2], "Attachment checksum mismatch")
            os.link(path, dest / mid)
    print("Restored", len(files), "attachments")
atomic_json(tmp / ".legacy-version", legacy_version())
(tmp / ".ready").touch()
tmp.rename(live)
if stage.exists():
    shutil.rmtree(stage)
