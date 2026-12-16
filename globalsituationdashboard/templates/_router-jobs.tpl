{{- define "worldmonitor.routerJobs" -}}
const fs = require('node:fs');
function adapt(job, changes) {
  const file = ((job.startsWith('_') || job.includes('/')) ? '' : 'seed-') + job + '.mjs';
  let source = fs.readFileSync('/app/scripts/' + file, 'utf8');
  for (const [before, after] of changes) {
    if (source.split(before).length !== 2) throw Error('Unexpected provider policy in ' + file);
    source = source.replace(before, () => after);
  }
  fs.writeFileSync('/work/' + require('node:path').basename(file), source);
}
{{ include "worldmonitor.publicJobs" . }}
{{- if eq (toString .Values.olaresEnv.USE_OLARES_ROUTER) "true" }}
// Use the existing Ollama transport for Router's OpenAI-compatible endpoint.
// Preserve upstream parsing, evidence validation and cache policies.
for (const [job, prefix, parallel] of [['cyber-incidents', 'EXTRACTION', 2], ['media-framing', 'FRAMING', 4]]) {
  adapt(job, [
    [prefix + "_PROVIDERS = ['openrouter', 'openrouter-free', 'openrouter-free-backup']", prefix + "_PROVIDERS = ['ollama']"],
    [prefix + '_MODELS = {', prefix + '_MODELS = {\n  ollama: process.env.OLLAMA_MODEL,'],
    ['const LLM_CONCURRENCY = ' + parallel + ';', 'const LLM_CONCURRENCY = 1;'],
    [', reasoning: { enabled: false }', ''],
  ]);
}
adapt('bundle-derived-signals', [
  ["requiredEnv: ['OPENROUTER_API_KEY']", "requiredEnv: ['OLLAMA_API_URL']"],
]);
{{- end }}
{{- end -}}
