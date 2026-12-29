{{- define "nofx.dataKey" -}}
set -eu
umask 077
key=/data/.data-encryption-key
sum=$key.sha256
fail() { echo "NOFX data key missing, invalid or inconsistent. Restore the matching key, checksum and database." >&2; exit 1; }
for file in "$key" "$sum"; do
  [ ! -L "$file" ] || fail
  [ ! -e "$file" ] || [ -f "$file" ] || fail
done
legacy=${LEGACY_DATA_KEY:-}
if [ -f "$key" ]; then
  [ "$(wc -c < "$key")" -eq 44 ] || fail
  value=$(cat "$key")
  [ -z "$legacy" ] || [ "$value" = "$legacy" ] || fail
elif [ -n "$legacy" ]; then
  value=$legacy
else
  for db in /data/data.db /data/data.db-* "$sum"; do
    [ ! -e "$db" ] && [ ! -L "$db" ] || fail
  done
  value=$("$OPENSSL_BIN" rand -base64 32)
fi
[ "${#value}" = 44 ] || fail
printf '%s' "$value" | grep -Eq '^[A-Za-z0-9+/]{43}[A-Za-z0-9+/=]$' || fail
digest=$(printf '%s' "$value" | sha256sum | cut -d ' ' -f1)
[ "${#digest}" = 64 ] || fail
if [ -f "$sum" ]; then
  [ "$(cat "$sum")" = "$digest" ] || fail
elif [ -z "$legacy" ]; then
  # A first install interrupted before database creation can safely retry.
  for db in /data/data.db /data/data.db-*; do
    [ ! -e "$db" ] && [ ! -L "$db" ] || fail
  done
fi
# Clean only abandoned temporary files. A stopped upgrade and resume may overlap.
find /data -maxdepth 1 -type f -name '.key.??????' -user 1000 -mmin +10 -delete
persist() {
  if [ ! -e "$1" ]; then
    temp=$(mktemp /data/.key.XXXXXX)
    trap 'rm -f "$temp"' EXIT
    printf '%s' "$2" > "$temp"
    sync "$temp"
    mv "$temp" "$1"
    sync /data
    trap - EXIT
  fi
  chmod 600 "$1"
}
persist "$key" "$value"
persist "$sum" "$digest"
{{- end -}}
