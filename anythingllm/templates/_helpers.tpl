{{- define "anythingllm.storagePath" -}}
{{- if and .Values.sysVersion (semverCompare ">=1.12.3-0" (toString .Values.sysVersion)) -}}
{{ .Values.userspace.appData }}
{{- else -}}
{{ .Values.userspace.appData }}/{{ .Release.Name }}
{{- end -}}
{{- end -}}
