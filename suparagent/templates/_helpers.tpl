{{- define "suparagent.healthCommand" -}}
["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]
{{- end -}}

{{- define "suparagent.env" -}}
- name: HOME
  value: /data
- name: SUPARAGENT_HOST
  value: 0.0.0.0
- name: SUPARAGENT_PORT
  value: "8000"
- name: SUPARAGENT_ALLOW_PUBLIC_BIND
  value: "1"
- name: SUPARAGENT_PUBLIC_URL
  value: "https://{{ .Values.domain.suparagent }}"
- name: TRUSTED_HOSTS
  value: "localhost,127.0.0.1,[::1],*.{{ .Values.user.zone }}"
# The Olares entrance sidecar forwards from the pod's own address, not loopback.
- name: POD_IP
  valueFrom:
    fieldRef:
      fieldPath: status.podIP
- name: TRUSTED_PROXIES
  value: "$(POD_IP)"
- name: DATABASE_BACKEND
  value: postgres
- name: POSTGRES_HOST
  value: "{{ .Values.postgres.host }}"
- name: POSTGRES_PORT
  value: "{{ .Values.postgres.port }}"
- name: POSTGRES_USER
  value: "{{ .Values.postgres.username }}"
- name: POSTGRES_DB
  value: "{{ .Values.postgres.databases.suparagent }}"
- name: POSTGRES_PASSWORD
  valueFrom:
    secretKeyRef:
      name: suparagent-app
      key: POSTGRES_PASSWORD
- name: LOCAL_EXECUTION_ENABLED
  value: "true"
- name: LOCAL_TOOLS_ENABLED
  value: "{{ get (default dict .Values.olaresEnv) "LOCAL_TOOLS_ENABLED" | toString | default "true" }}"
- name: LOCAL_WORKSPACE_ROOT
  value: /data/workspace
- name: ATTACHMENTS_DIR
  value: /data/attachments
- name: DECISION_LOG_DIR
  value: /data/decisions
- name: ENGINE_PROCESS_DIR
  value: /data/engines
- name: AUTH_LIMITS_DIR
  value: /data/auth-limits
- name: LOOPBACK_TRUST
  value: "off"
- name: OLARES_ROUTER_BASE_URL
  value: "https://router.{{ .Values.user.zone }}/v1"
- name: LOCAL_CLAUDE_CLI_PATH
  value: /data/cli/bin/claude
# Claude Code talks to Router's Anthropic-compatible API. Router needs no key from an
# app pod, but the CLI only counts itself signed in with one.
- name: ANTHROPIC_BASE_URL
  value: "https://router.{{ .Values.user.zone }}"
- name: ANTHROPIC_AUTH_TOKEN
  value: olares-router
- name: ANTHROPIC_MODEL
  value: default-chat
- name: ANTHROPIC_DEFAULT_OPUS_MODEL
  value: default-chat
- name: ANTHROPIC_DEFAULT_SONNET_MODEL
  value: default-chat
- name: ANTHROPIC_DEFAULT_HAIKU_MODEL
  value: default-chat
- name: CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC
  value: "1"
{{- end -}}
