{{- define "searxng.engineFlags" -}}
disabled: {{ . }}
{{- if not . }}
inactive: false
{{- end }}
{{- end }}

{{- define "searxng.enginePreferences" -}}
{{- $preferences := dict }}
{{- $env := .Values.olaresEnv | default dict }}
{{- range $key := list "SEARXNG_ENABLED_ENGINES" "SEARXNG_DISABLED_ENGINES" }}
{{- range splitList "," (index $env $key | default "") }}
{{- with trim . }}
{{- $name := lower . }}
{{- /* On image upgrades, check engines[].name in the new searx/settings.yml for mixed-case names and test their lowercase inputs here. */}}
{{- if eq $name "torznab eztv" }}
{{- $name = "Torznab EZTV" }}
{{- end }}
{{- $_ := set $preferences $name (eq $key "SEARXNG_DISABLED_ENGINES") }}
{{- end }}
{{- end }}
{{- end }}
{{- $preferences | toJson }}
{{- end }}

{{- define "searxng.contactURL" -}}
{{- index (.Values.olaresEnv | default dict) "SEARXNG_CONTACT_URL" | default "" | trim -}}
{{- end }}

{{- define "searxng.defaultLanguage" -}}
{{- index (.Values.olaresEnv | default dict) "SEARXNG_DEFAULT_LANGUAGE" | default "" | trim | default "all" -}}
{{- end }}
