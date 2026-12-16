{{/*
Return a stored key from the worldmonitor-internal Secret, or mint a new one.
Rotating: delete the Secret and upgrade; the anonymous browser sessions signed
with the old WM_SESSION_SECRET become invalid.
*/}}
{{- define "worldmonitor.internalSecret" -}}
{{- $root := index . 0 -}}
{{- $key := index . 1 -}}
{{/* Each workload includes secret.yaml again to compute its checksum. */}}
{{- if not (hasKey $root.Values "_internalKeys") -}}
{{- $existing := lookup "v1" "Secret" $root.Release.Namespace "worldmonitor-internal" | default dict -}}
{{- $_ := set $root.Values "_internalKeys" ($existing.data | default dict) -}}
{{- end -}}
{{- $keys := $root.Values._internalKeys -}}
{{- if not (get $keys $key) -}}
{{- $_ := set $keys $key (randAlphaNum 64 | b64enc) -}}
{{- end -}}
{{- get $keys $key | b64dec -}}
{{- end -}}

{{/* Share a single lookup-backed credential across web and both gateway ports. */}}
{{- define "worldmonitor.operatorKeys" -}}
{{- $raw := .Values.olaresEnv.WORLDMONITOR_VALID_KEYS | default "" -}}
{{- if $raw -}}
  {{- $keys := list -}}
  {{- range $value := splitList "," $raw -}}
    {{- if trim $value -}}{{- $keys = append $keys (trim $value) -}}{{- end -}}
  {{- end -}}
  {{- required "Set a non-empty operator key or clear the field" (join "," $keys) -}}
{{- else -}}
  {{- include "worldmonitor.internalSecret" (list . "MCP_OPERATOR_KEY") -}}
{{- end -}}
{{- end -}}
