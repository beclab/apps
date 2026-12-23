{{/*
MCP bearer token from OPENTV_MCP_TOKEN; empty means the MCP entrance is open.
*/}}
{{- define "opentv.mcpToken" -}}
{{- if .Values.olaresEnv -}}
{{- .Values.olaresEnv.OPENTV_MCP_TOKEN | default "" | trim -}}
{{- end -}}
{{- end -}}
