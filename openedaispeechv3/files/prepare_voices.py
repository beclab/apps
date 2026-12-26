"""Stage the image's default voices before starting the speech service."""
import json
from http.client import HTTPException
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from piper.download import ensure_voice_exists, get_file_hash, get_voices

root = Path("/app/voices")
names = ("en_GB-northern_english_male-medium", "en_US-libritts_r-medium")
socket.setdefaulttimeout(45)

# Handle a partial XTTS download on container restarts as well as Pod recreation.
tts = root / "tts"
model = tts / "tts_models--multilingual--multi-dataset--xtts"
if tts.is_symlink() or model.is_symlink():
    raise SystemExit("Refusing a linked XTTS cache path")
if model.is_dir():
    entries = list(model.iterdir())
    partial = tts / ".xtts-interrupted"
    if not entries:
        model.rmdir()
    elif (entries == [model / "model.pth"] and not entries[0].is_symlink()
          and entries[0].is_file()):
        if partial.is_symlink() or partial.exists():
            print("Previous incomplete XTTS download already saved. Check the voice cache before retrying.")
        else:
            model.rename(partial)
            print("Saved incomplete XTTS download in voices/tts/.xtts-interrupted")


def piper(stage):
    index = root / "voices.json"
    try:
        voices = json.loads(index.read_bytes()) if index.is_file() else {}
    except ValueError:
        voices = {}
    if not isinstance(voices, dict) or not all(name in voices for name in names):
        voices = get_voices(stage, update_voices=True)
    for name in names:
        if not isinstance(voices.get(name), dict) or not voices[name].get("files"):
            raise ValueError("Invalid Piper metadata")
        files = voices[name]["files"]
        for suffix in (".onnx", ".onnx.json"):
            filename = name + suffix
            if not any(Path(k).name == filename for k in files):
                raise ValueError("Incomplete Piper voice list")
    if (stage / "voices.json").exists():
        (stage / "voices.json").replace(index)
    # A later timeout should not discard an already verified voice.
    for name in names:
        ensure_voice_exists(name, [root], stage, voices)
        for key, spec in voices[name]["files"].items():
            path = stage / Path(key).name
            if path.exists() and get_file_hash(path) != spec["md5_digest"]:
                raise ValueError("Incomplete Piper download")
        for path in stage.iterdir():
            path.replace(root / path.name)


def samples():
    # Reference clips are independent of Piper. A missing clip only affects
    # voices that use it. Retry just the missing clips on the next startup.
    for voice in ("alloy", "echo", "fable", "onyx", "nova", "shimmer"):
        target = root / (voice + ".wav")
        try:
            if target.is_symlink():
                raise ValueError("Linked voice sample")
            if target.is_file() and target.stat().st_size > 44:
                continue
            with tempfile.TemporaryDirectory(dir=root) as directory:
                sample = Path(directory) / "sample.wav"
                temp = Path(directory) / target.name
                subprocess.run(["curl", "-fsSL", "--connect-timeout", "5", "--max-time", "15",
                                "-o", str(sample), f"https://cdn.openai.com/API/docs/audio/{voice}.wav"],
                               check=True)
                subprocess.run(["ffmpeg", "-loglevel", "error", "-xerror", "-i", str(sample),
                                "-ar", "22050", "-ac", "1", str(temp)], check=True, timeout=20)
                if temp.stat().st_size <= 44:
                    raise ValueError("Empty voice sample")
                temp.replace(target)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print(f"Warning: XTTS sample {target.name} unavailable ({type(exc).__name__}). "
                  "Continuing with available voices. Retry on restart.", flush=True)


for attempt in range(1, 7):
    try:
        with tempfile.TemporaryDirectory(dir=root) as directory:
            piper(Path(directory))
        break
    except (OSError, ValueError, KeyError, HTTPException, subprocess.CalledProcessError) as exc:
        print(f"Piper setup attempt {attempt} failed ({type(exc).__name__})", flush=True)
        if attempt == 6:
            raise
        time.sleep(5 * attempt)


samples()
