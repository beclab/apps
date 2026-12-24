{{- /* llmbase.gpuMiB: normalize a GPU-memory quantity to a BARE MiB integer for
       HAMi's nvidia.com/gpumem. Its base unit is MiB and the value MUST be a
       plain integer — a Mi/Gi suffix is misread by the scheduler (e.g. "6144Mi"
       -> 6442450944). Accepts 8Gi / 8G / 8192Mi / 8192M / 8192 and returns MiB.
       Usage: {{ include "llmbase.gpuMiB" ($oe.X_REQUIRED_GPU_MEMORY | default "4096") }} */ -}}
{{- define "llmbase.gpuMiB" -}}
{{- $g := trim . -}}
{{- if hasSuffix "Gi" $g -}}
{{- mul (int (trimSuffix "Gi" $g)) 1024 -}}
{{- else if hasSuffix "G" $g -}}
{{- mul (int (trimSuffix "G" $g)) 1024 -}}
{{- else if hasSuffix "Mi" $g -}}
{{- int (trimSuffix "Mi" $g) -}}
{{- else if hasSuffix "M" $g -}}
{{- int (trimSuffix "M" $g) -}}
{{- else -}}
{{- int $g -}}
{{- end -}}
{{- end -}}
{{- define "llamacppmuseglimmer15nvfp4.engineArgs" -}}
{{- . | trim | default "-np 4 --kv-unified --kv-unified-per-slot 262144 --no-context-shift -ngl all -ngld all -fa on --fit off -ctk q4_0 -ctv q4_0 -ctkd q4_0 -ctvd q4_0 --spec-type draft-dflash2 --spec-draft-n-max 15 -b 512 -ub 256 --cache-prompt --cache-ram 0 --ctx-checkpoints 0 --image-max-tokens 512 --jinja --reasoning-effort low --timeout 3600 --no-webui" -}}
{{- end -}}
