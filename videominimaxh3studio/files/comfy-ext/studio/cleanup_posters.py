"""Verify and clean legacy Studio previews after upgrading the backend."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from . import media


POSTER_NAME = re.compile(r"[0-9a-f]{32}\.webp")


def legacy_posters(root):
    def previews(directory):
        for path in sorted(directory.iterdir()):
            if POSTER_NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file():
                yield path

    yield from previews(root)
    users = root / ".users"
    if not users.is_symlink() and users.is_dir():
        for directory in sorted(users.iterdir()):
            if not directory.is_symlink() and directory.is_dir():
                yield from previews(directory)


def cleanup(data, apply=False):
    data = Path(data).resolve(strict=True)
    root = data / "studio" / "posters"
    if root != root.resolve():
        raise ValueError("Studio preview directory must not be a symlink")

    report = {"removable": [], "removed": [], "blocked": {}}
    candidates = list(legacy_posters(root)) if root.exists() else []
    if not candidates:
        return report

    db_uri = (data / "db" / "studio.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(db_uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        assets = {a["id"]: a for a in db.execute("SELECT id, path, kind, duration, deleted FROM assets")}

    originals = {os.path.realpath(a["path"]) for a in assets.values() if not a["deleted"]}
    for path in candidates:
        name = path.relative_to(root).as_posix()
        if str(path) in originals:
            report["blocked"][name] = "This file is recorded as an original"
            continue
        asset = assets.get(path.stem)
        if asset and not asset["deleted"]:
            try:
                if not media.poster(asset["path"], asset["kind"], asset["duration"]):
                    raise ValueError("No preview for this media type")
            except Exception as e:
                report["blocked"][name] = f"Cannot rebuild preview: {e}"
                continue
        if not apply:
            report["removable"].append(name)
            continue
        try:
            if path != path.resolve():
                raise ValueError("Preview path changed to a symlink")
            path.unlink(missing_ok=True)
            report["removed"].append(name)
        except (OSError, ValueError) as e:
            report["blocked"][name] = str(e)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, help="Studio appData directory (STUDIO_DATA)")
    parser.add_argument("--apply", action="store_true", help="Delete previews that pass verification")
    args = parser.parse_args()
    try:
        report = cleanup(args.data, args.apply)
    except (OSError, ValueError, sqlite3.Error) as e:
        parser.exit(1, f"{e}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["blocked"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
