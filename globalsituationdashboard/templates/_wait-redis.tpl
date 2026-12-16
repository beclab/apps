{{- define "worldmonitor.waitRedis" -}}
# runSeed exits successfully if Redis is unavailable at startup.
# Wait for a real response before starting the refresh timers.
until node -e '
  fetch(process.env.UPSTASH_REDIS_REST_URL, {
    method: "POST",
    headers: {Authorization: "Bearer " + (process.env.UPSTASH_REDIS_REST_TOKEN || process.env.REDIS_TOKEN)},
    body: JSON.stringify(["PING"]),
    signal: AbortSignal.timeout(30000)
  }).then(r => r.json()).then(r => process.exit(r.result === "PONG" ? 0 : 1))
    .catch(() => process.exit(1))'; do
  sleep 5
done
{{- end -}}
