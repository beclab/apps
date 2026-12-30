{{/*
Every host that serves the Web entrance: public domains plus the LAN olares.local forms.
*/}}
{{- define "opentv.webHosts" -}}
{{- $hosts := list -}}
{{- range splitList "," (.Values.domain.opentv | default "") -}}
{{- $host := trim . -}}
{{- if $host -}}
{{- $hosts = append $hosts $host -}}
{{- end -}}
{{- end -}}
{{- if $hosts -}}
{{- $prefix := first (splitList "." (first $hosts)) -}}
{{- $hosts = append $hosts (printf "%s.%s.olares.local" $prefix .Values.bfl.username) -}}
{{- $hosts = append $hosts (printf "%s-%s-olares.local" $prefix .Values.bfl.username) -}}
{{- end -}}
{{- join "," (uniq $hosts) -}}
{{- end -}}

{{/*
MCP bearer token from OPENTV_MCP_TOKEN; empty means the MCP entrance is open.
*/}}
{{- define "opentv.mcpToken" -}}
{{- if .Values.olaresEnv -}}
{{- .Values.olaresEnv.OPENTV_MCP_TOKEN | default "" | trim -}}
{{- end -}}
{{- end -}}
