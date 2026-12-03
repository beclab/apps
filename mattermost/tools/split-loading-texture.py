"""Regenerate the entry and SVG when updating the pinned Mattermost image.

Extract /mattermost/client/root.html from that image (e.g. with docker cp).
Run this script with the extracted path and the new Chart appVersion.
The generated entry keeps the original hashed JS/CSS URLs and server title placeholder.
"""

import hashlib
from pathlib import Path
import re
import sys


def split(source, version):
    document = source.read_bytes()
    paths = list(re.finditer(rb'<path d="([^"]+)" class="LoadingScreen__background-texture"/>', document))
    if not paths or any(left.end() != right.start() for left, right in zip(paths, paths[1:])):
        raise ValueError("The loading screen layout has changed. Inspect the upstream template.")
    geometry = b" ".join(match[1] for match in paths)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><path id="texture" d="' + geometry + b'"/></svg>'
    link = b'<use class="LoadingScreen__background-texture" href="/static/olares-loading-texture.svg#texture"/>'
    result = document[:paths[0].start()] + link + document[paths[-1].end():]
    if len(result) >= 32768 or b'<title>Mattermost</title>' not in result:
        raise ValueError("Unexpected entry size or missing upstream title template")
    directory = Path(__file__).resolve().parents[1] / "files" / "web" / version
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "root.html").write_bytes(result)
    (directory / "loading-texture.svg").write_bytes(svg)
    print(f"{len(paths)} paths, {len(result)} HTML bytes, source SHA-256 {hashlib.sha256(document).hexdigest()}")


if __name__ == "__main__":
    split(Path(sys.argv[1]), sys.argv[2])
