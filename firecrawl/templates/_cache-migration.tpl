{{/* Copy legacy data before exposing it to the service. All moves stay on appData. */}}
{{- define "firecrawl.migrateAppCache" -}}
set -eu
source=/old-data
dest=/new-data
marker="$dest/.migration_from_appcache_done"
pending="$dest/.migration_from_appcache_pending"
exists() { [ -e "$1" ] || [ -L "$1" ]; }
fail() { echo "[migrate] $*" >&2; exit 1; }

if [ -f "$marker" ]; then
  exit 0
fi
if ! exists "$pending"; then
  contents=$(ls -A "$dest" && printf .)
  if [ "$contents" != "." ]; then
    echo "[migrate] retaining existing appData"
    touch "$marker"
    exit 0
  fi
  mkdir -m 700 "$pending"
fi
[ -d "$pending" ] && [ ! -L "$pending" ] || fail "invalid migration directory"
if [ ! -d "$pending/ready" ]; then
  # Never suppress a listing or copy error: an unreadable source is not an empty source.
  [ -x "$source" ] || fail "cannot traverse legacy directory"
  ls -A "$source" >/dev/null
  for path in "$source/${marker##*/}" "$source/${pending##*/}"; do
    if exists "$path"; then fail "legacy data uses a reserved migration name"; fi
  done
  if [ -d "$pending/copying" ]; then
    # Copied directories may be read-only. Only adjust our private staging directories.
    find "$pending/copying" -type d -exec chmod u+rwx {} \;
    rm -rf "$pending/copying"
  fi
  mkdir "$pending/copying"
  cp -RP "$source/." "$pending/copying/"
  chmod u+rwx "$pending/copying"
  mv "$pending/copying" "$pending/ready"
fi
# Each rename is atomic. After an interruption only unpublished entries remain here.
for path in "$pending/ready"/* "$pending/ready"/.[!.]* "$pending/ready"/..?*; do
  exists "$path" || continue
  target="$dest/${path##*/}"
  if exists "$target"; then fail "refusing to overwrite existing appData"; fi
  mv "$path" "$target"
done
touch "$marker"
rmdir "$pending/ready" "$pending"
echo "[migrate] complete"
{{- end -}}
