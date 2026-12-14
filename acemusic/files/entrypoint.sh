#!/bin/sh
# Start-up of the acemusic container, kept in the chart (ConfigMap) so the
# engine image stays an unmodified build of upstream ACE Music.
#
# Waits until Model Console has every model (lm/, dit/, decoder/, drafter/,
# sheetsage2/), prepares the DSpark music drafter and the SheetSage2 folder for
# covers, then runs `acemusic serve` with the BF16 language model in the
# foreground. Extra arguments go to `acemusic serve`.
set -eu

CONSOLE_URL=${CONSOLE_URL:-http://127.0.0.1:8090}
MODELS=${ACEMUSIC_MODELS:-/data/models}
OUT=${ACEMUSIC_OUT:-/data/appData/outputs}
PORT=${ACEMUSIC_PORT:-23765}
SHEETSAGE2_VENV=${SHEETSAGE2_VENV:-/opt/sheetsage2/.venv}

ready() {
  curl -fsS --max-time 5 "$CONSOLE_URL/api/status" | "$ACEMUSIC_PYTHON" -I -c '
import json, sys
models = json.load(sys.stdin).get("models", {})
sys.exit(0 if models.get("items") and models.get("state") == "done" else 1)
'
}

echo "acemusic: waiting for Model Console ($CONSOLE_URL) to finish the models"
until ready 2>/dev/null; do
  sleep 5
done
echo "acemusic: models ready"

mkdir -p "$OUT" "$HOME" "${XDG_DATA_HOME:?}/acemusic" "${XDG_CONFIG_HOME:?}/acemusic" "${XDG_CACHE_HOME:?}"

# DSpark speculative decoding. vLLM cannot read the released drafter as it is:
# like `acemusic setup --with-drafter`, reduce it to the music vocabulary into
# lm/.acemusic/drafter (a verified cache is reused, under the script's own
# lock, so installs sharing the models folder agree). The saved
# `music_drafter_target` makes the service use it and raises vLLM's KV cache.
target="$MODELS/lm"
drafter_target=""
if [ -f "$MODELS/drafter/model.safetensors" ]; then
  echo "acemusic: preparing the music drafter for $target"
  if "$ACEMUSIC_PYTHON" -I -u -m acemusic.backend.pytorch.lm_reduce_drafter "$MODELS/drafter" "$target"; then
    drafter_target="$target"
  else
    echo "acemusic: drafter preparation failed; continuing without speculative decoding" >&2
  fi
fi
# Covers. ACE runs SheetSage2 from a folder holding SheetSage2/,
# MERT-v2-FullSong/ and .venv/ (docs/COVER.md). Assemble that folder per
# install from links: the weights Model Console downloaded and the environment
# built into the image. Registering it in the settings makes the page's cover
# ready at once, without its install guide.
sheetsage2=""
if [ -x "$SHEETSAGE2_VENV/bin/python" ] && [ -f "$MODELS/sheetsage2/SheetSage2/model.safetensors" ]; then
  sheetsage2="$HOME/sheetsage2"
  mkdir -p "$sheetsage2"
  ln -sfn "$MODELS/sheetsage2/SheetSage2" "$sheetsage2/SheetSage2"
  ln -sfn "$MODELS/sheetsage2/MERT-v2-FullSong" "$sheetsage2/MERT-v2-FullSong"
  ln -sfn "$SHEETSAGE2_VENV" "$sheetsage2/.venv"
  echo "acemusic: SheetSage2 for covers in $sheetsage2"
else
  echo "acemusic: SheetSage2 is not available; covers are off" >&2
fi

SETTINGS="$XDG_CONFIG_HOME/acemusic/settings.json" DRAFTER_TARGET="$drafter_target" MODELS="$MODELS" OUT="$OUT" \
  SHEETSAGE2="$sheetsage2" "$ACEMUSIC_PYTHON" -I -c '
import json, os, pathlib
e = os.environ
p = pathlib.Path(e["SETTINGS"])
s = json.loads(p.read_text()) if p.is_file() else {}
s["models"] = e["MODELS"]
s["audio"] = e["OUT"]
s["music_drafter_target"] = e["DRAFTER_TARGET"] or None
# The image pins the ACE commit; a newer GitHub release is not an update here.
s["check_updates"] = False
if e["SHEETSAGE2"]:
    s["sheetsage2"] = e["SHEETSAGE2"]
else:
    s.pop("sheetsage2", None)
p.write_text(json.dumps(s, indent=2))
'

# `acemusic serve` restarts itself (exit 75) without --models/--out after some
# settings changes and then falls back to $XDG_DATA_HOME/acemusic/{models,outputs}:
# point those at the same folders.
ln -sfn "$MODELS" "$XDG_DATA_HOME/acemusic/models"
ln -sfn "$OUT" "$XDG_DATA_HOME/acemusic/outputs"
# The service looks for a source checkout above its working directory.
cd "$HOME"

exec acemusic serve \
  --port "$PORT" \
  --models "$MODELS" \
  --out "$OUT" \
  --backend pytorch \
  --lm-backend vllm \
  --precision bf16 \
  "$@"
