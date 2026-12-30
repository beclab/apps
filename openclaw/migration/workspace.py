"""Consolidate documents from the old, per-profile SSH copy before startup."""
import hashlib
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

# Default main agent, agent scope and the chart's fixed workspace path.
SCOPE = "openclaw-ssh-workspace-aa785ee40b64b730b9586906f9807246"
TEMPLATES = {
    "USER.md": "ef6345cb0a37ba8e6f735ff22d6a8d76a172927a5a5596765ab19bb37b98de8d",
    "IDENTITY.md": "887dead7ebb1530e315e894733d40a523579e08a6f90e1c111ee8216703b866a",
    "AGENTS.md": "e6f1cabc10593570dd129b07f8b7e5e53f41248ec7b1a17b7526c712772c0cfb",
    "SOUL.md": "40baad20ad64dd4178ee6508eec1d45ad2c8ce0c3fc06e801732e6d624c04788",
}
MEMORY = {*TEMPLATES, "MEMORY.md", "TOOLS.md", "HEARTBEAT.md"}


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def directory(p):
    if p.is_symlink():
        raise ValueError("unsafe workspace directory")
    p.mkdir(exist_ok=True, mode=0o700)


def copy(source, target):
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as out:
        try:
            with os.fdopen(os.open(source, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                shutil.copyfileobj(f, out)
            out.flush()
            os.fsync(out.fileno())
            os.replace(out.name, target)
        finally:
            Path(out.name).unlink(missing_ok=True)


def activate(profile, cfg, legacy=Path("/legacy-home")):
    defaults = cfg.get("agents", {}).get("defaults", {})
    sandbox = defaults.get("sandbox", {})
    ssh = sandbox.get("ssh", {})
    root = ssh.get("workspaceRoot", "")
    workspace = profile / "workspace"
    if profile.is_symlink() or workspace.is_symlink():
        raise ValueError("unsafe active workspace path")
    if (defaults.get("workspace") != str(workspace) or sandbox.get("backend") != "ssh"
            or sandbox.get("scope") != "agent" or sandbox.get("workspaceAccess") != "rw"
            or not isinstance(root, str) or not re.fullmatch("/home/sandbox/(workspace|import-[0-9a-f]{20})", root)):
        return False

    directory(workspace)
    source = legacy / Path(root).name / SCOPE / "workspace"
    if source.is_dir() and source.resolve() == source:
        # Only promote plain memory files. Keep all previous SSH data intact.
        candidates = [source / name for name in MEMORY]
        if (source / "memory").is_dir() and not (source / "memory").is_symlink():
            candidates.extend((source / "memory").glob("*.md"))
        for src in candidates:
            if src.is_symlink() or not src.is_file():
                continue
            st = src.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > 4 * 1024**2:
                continue
            rel = src.relative_to(source)
            dst = workspace / rel
            if dst.parent.is_symlink() or dst.is_symlink() or (dst.parent.exists() and not dst.parent.is_dir()):
                continue
            directory(dst.parent)
            if dst.exists():
                if not dst.is_file() or dst.stat().st_nlink != 1:
                    continue
                old, new = digest(dst), digest(src)
                if new == old or new == TEMPLATES.get(str(rel)):
                    continue
                if old != TEMPLATES.get(str(rel)):
                    # Both sides have edits. Archive the Gateway copy before replacement.
                    backup = profile / "workspace-before-ssh"
                    directory(backup)
                    directory(backup / rel.parent)
                    saved = backup / rel
                    if saved.is_symlink() or (saved.exists() and (not saved.is_file() or digest(saved) != old)):
                        raise ValueError("existing workspace backup differs")
                    if not saved.exists():
                        copy(dst, saved)
            copy(src, dst)
    ssh["workspaceRoot"] = "/workspaces"
    return True
