{{/* Pin the release so saved image values cannot retain an older runtime on upgrade. */}}
{{- define "unsloth.imageTag" -}}nightly-2026.12.25{{- end -}}
{{- define "unsloth.image" -}}docker.io/beclab/unsloth-unsloth:{{ include "unsloth.imageTag" . }}{{- end -}}
