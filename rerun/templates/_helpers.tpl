{{- define "rerun.cluster" -}}
{{- if lookup "v1" "Namespace" "" .Release.Namespace -}}true{{- end -}}
{{- end -}}

{{- define "rerun.supabaseHost" -}}
{{- $settings := lookup "v1" "ConfigMap" (printf "supabase-%s" (.Values.bfl.username | default "")) "supabase-environment" | default dict -}}
{{- $url := get ($settings.data | default dict) "SUPABASE_PUBLIC_URL" | default "" -}}
{{- if and (not $url) (include "rerun.cluster" .) -}}
{{- fail "Install the Supabase app for this Olares user before Rerun." -}}
{{- end -}}
{{- $url | default "supabase.invalid" | trimPrefix "https://" | trimSuffix "/" -}}
{{- end -}}

{{- define "rerun.sessionPoolPort" -}}
{{- $user := .Values.bfl.username | default "" -}}
{{- $app := lookup "app.bytetrade.io/v1alpha1" "Application" "" (printf "supabase-%s-supabase" $user) | default dict -}}
{{- $port := 0 -}}
{{- range (($app.spec | default dict).ports | default list) -}}
{{- if eq (.name | toString) "postgres-session" -}}{{- $port = .exposePort | int -}}{{- end -}}
{{- end -}}
{{- if and (not $port) (include "rerun.cluster" .) -}}
{{- fail "The Supabase app does not publish its postgres-session port." -}}
{{- end -}}
{{- $port -}}
{{- end -}}

{{- define "rerun.clientKeys" -}}
{{- $env := .Values.olaresEnv | default dict -}}
SUPABASE_SECRET_KEY: {{ get $env "SUPABASE_SECRET_KEY" | b64enc | quote }}
{{- end -}}

{{- define "rerun.mailSecurity" -}}
{{- $env := .Values.olaresEnv | default dict -}}
{{- $protocol := get $env "MAIL_SECURITY_PROTOCOLS" | default "" | toString | lower -}}
{{- if eq $protocol "ssl" -}}implicit
{{- else if has $protocol (list "tls" "starttls") -}}starttls
{{- else if eq $protocol "none" -}}none
{{- else if eq (get $env "MAIL_USE_SSL" | default "" | toString | lower) "true" -}}implicit
{{- else if eq (get $env "MAIL_USE_TLS" | default "" | toString | lower) "true" -}}starttls
{{- end -}}
{{- end -}}

{{- define "rerun.mailSettings" -}}
{{- range $name := list "MAIL_SERVER" "MAIL_PORT" "MAIL_USERNAME" "MAIL_PASSWORD" "MAIL_FROM" }}
{{ $name }}: {{ get ($.Values.olaresEnv | default dict) $name | default "" | toString | b64enc | quote }}
{{- end }}
MAIL_SECURITY: {{ include "rerun.mailSecurity" . | b64enc | quote }}
{{- end -}}
