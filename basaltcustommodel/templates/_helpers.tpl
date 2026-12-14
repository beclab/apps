{{- /* llmbase.gpuMiB: normalize a GPU-memory quantity to a BARE MiB integer for
       HAMi's nvidia.com/gpumem. Its base unit is MiB and the value MUST be a
       plain integer — a Mi/Gi suffix is misread by the scheduler (e.g. "6144Mi"
       -> 6442450944). Accepts 8Gi / 8G / 8192Mi / 8192M / 8192 and returns MiB. */ -}}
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

{{- define "basalt.hfPath" -}}
/cache/hf/hub
{{- end -}}

{{- /* basalt.normalizeModelSource: canonicalise a MODEL_SOURCE entry to the
       hf:// scheme that llm-init and the engine parse. Accepts a bare
       owner/repo, hf://owner/repo, or a https://huggingface.co/ owner/repo link
       and returns hf://owner/repo; trailing flags such as --include are kept. */ -}}
{{- define "basalt.normalizeModelSource" -}}
{{- $v := toString . | trim -}}
{{- if not $v -}}
{{- "" -}}
{{- else -}}
{{- printf "hf://%s" (regexReplaceAll `^(?:hf://|https?://huggingface\.co/)?` $v "") -}}
{{- end -}}
{{- end -}}

{{- define "basalt.runStateSubpath" -}}
{{- /* Readiness, model_path and model-spec belong to one model identity.
       Include the source and public name so a different model cannot inherit
       an old ready sentinel or model card. Keep ENGINE_ARGS out: tuning must
       preserve the card for the same weights. */ -}}
{{- $oe := .Values.olaresEnv | default dict -}}
{{- $identity := list ($oe.MODEL_NAME | default "") (include "basalt.normalizeModelSource" ($oe.MODEL_SOURCE | default "")) | toJson | sha256sum | trunc 20 -}}
{{- printf "llm-init-run/%s/model-%s" .Release.Name $identity -}}
{{- end -}}

{{- define "basalt.runStateHostPath" -}}
{{- $us := .Values.userspace | default dict -}}
{{- printf "%s/%s" ($us.appCommon | default "/olares/common") (include "basalt.runStateSubpath" .) -}}
{{- end -}}

{{- define "basalt.dataHostPath" -}}
{{- $us := .Values.userspace | default dict -}}
{{- printf "%s/huggingface/basalt-data/%s" ($us.appCommon | default "/olares/common") .Release.Name -}}
{{- end -}}

{{- /* basalt.resources: engine resources as JSON; an env value wins over the
       chart default in values.yaml basalt.defaults. */ -}}
{{- define "basalt.resources" -}}
{{- $oe := .Values.olaresEnv | default dict -}}
{{- $d := (.Values.basalt | default dict).defaults | default dict -}}
{{- dict
      "cpuRequest" (toString ($oe.BASALT_CPU_REQUEST | default $d.cpuRequest | default "200m"))
      "memoryRequest" (toString ($oe.BASALT_MEMORY_REQUEST | default $d.memoryRequest | default "2Gi"))
      "cpuLimit" (toString ($oe.BASALT_CPU_LIMIT | default $d.cpuLimit | default "8"))
      "memoryLimit" (toString ($oe.BASALT_MEMORY_LIMIT | default $d.memoryLimit | default "35Gi"))
      "gpuMemory" (toString ($oe.BASALT_REQUIRED_GPU_MEMORY | default $d.gpuMemory | default "4096"))
    | toJson -}}
{{- end -}}

{{- /* basalt.cpuMilli: "8" / "200m" -> millicores, for comparing request and limit. */ -}}
{{- define "basalt.cpuMilli" -}}
{{- $c := trim . -}}
{{- if hasSuffix "m" $c -}}{{- int (trimSuffix "m" $c) -}}
{{- else -}}{{- mul (int $c) 1000 -}}{{- end -}}
{{- end -}}

{{- /* basalt.memMiB: "35Gi" / "512Mi" -> MiB, for comparing request and limit. */ -}}
{{- define "basalt.memMiB" -}}
{{- $m := trim . -}}
{{- if hasSuffix "Gi" $m -}}{{- mul (int (trimSuffix "Gi" $m)) 1024 -}}
{{- else -}}{{- int (trimSuffix "Mi" $m) -}}{{- end -}}
{{- end -}}

{{- /* basalt.vision: the engine image reader is on when the clone selects the Vision capability. */ -}}
{{- define "basalt.vision" -}}
{{- $oe := .Values.olaresEnv | default dict -}}
{{- if contains "vision" ($oe.MODEL_SUPPORTS | default "") -}}dynamic{{- else -}}off{{- end -}}
{{- end -}}

{{- /* basalt.validate: cross-field rules the manifest regexes cannot express. */ -}}
{{- define "basalt.validate" -}}
{{- $oe := .Values.olaresEnv | default dict -}}
{{- $supports := splitList "," ($oe.MODEL_SUPPORTS | default "") | compact -}}
{{- if and (has "none" $supports) (gt (len $supports) 1) -}}
{{- fail "MODEL_SUPPORTS: None cannot be combined with Vision, Tools, or Thinking" -}}
{{- end -}}
{{- $res := include "basalt.resources" . | fromJson -}}
{{- if gt (int (include "basalt.memMiB" $res.memoryRequest)) (int (include "basalt.memMiB" $res.memoryLimit)) -}}
{{- fail (printf "BASALT_MEMORY_REQUEST %s is above BASALT_MEMORY_LIMIT %s" $res.memoryRequest $res.memoryLimit) -}}
{{- end -}}
{{- if gt (int (include "basalt.cpuMilli" $res.cpuRequest)) (int (include "basalt.cpuMilli" $res.cpuLimit)) -}}
{{- fail (printf "BASALT_CPU_REQUEST %s is above BASALT_CPU_LIMIT %s" $res.cpuRequest $res.cpuLimit) -}}
{{- end -}}
{{- $max := (.Values.basalt | default dict).max | default dict -}}
{{- $maxCpu := toString ($max.cpu | default "20") -}}
{{- $maxMem := toString ($max.memory | default "84Gi") -}}
{{- $maxGpu := toString ($max.gpuMemory | default "23Gi") -}}
{{- if gt (int (include "basalt.cpuMilli" $res.cpuLimit)) (int (include "basalt.cpuMilli" $maxCpu)) -}}
{{- fail (printf "BASALT_CPU_LIMIT %s is above the %s-core ceiling" $res.cpuLimit $maxCpu) -}}
{{- end -}}
{{- if gt (int (include "basalt.memMiB" $res.memoryLimit)) (int (include "basalt.memMiB" $maxMem)) -}}
{{- fail (printf "BASALT_MEMORY_LIMIT %s is above the %s ceiling" $res.memoryLimit $maxMem) -}}
{{- end -}}
{{- if gt (int (include "llmbase.gpuMiB" $res.gpuMemory)) (int (include "llmbase.gpuMiB" $maxGpu)) -}}
{{- fail (printf "BASALT_REQUIRED_GPU_MEMORY %s is above the %s ceiling" $res.gpuMemory $maxGpu) -}}
{{- end -}}
{{- end -}}

{{- /* basalt.effectiveModelName: the public model id the engine serves. Uses
       MODEL_NAME when the clone sets it; otherwise derives a slug from the first
       hf:// repository in MODEL_SOURCE — "<publisher>_<repo basename>", both
       lowercased with runs of non-alphanumerics collapsed to "-" and edges
       trimmed — so llm-init (whose config hard-requires MODEL_NAME) and the
       engine agree on one value, and two repos sharing a basename under
       different HF publishers still derive distinct names. A single-segment
       repo (no publisher) keeps the bare basename. Mirrors derive_model_name
       in wrappers.yaml. */ -}}
{{- define "basalt.effectiveModelName" -}}
{{- $oe := .Values.olaresEnv | default dict -}}
{{- $user := toString ($oe.MODEL_NAME | default "") -}}
{{- if $user -}}
{{- $user -}}
{{- else -}}
{{- $source := include "basalt.normalizeModelSource" ($oe.MODEL_SOURCE | default "") -}}
{{- $seg := trim (first (splitList "," $source)) -}}
{{- $repo := regexReplaceAll `^hf://([^ ]+).*$` $seg "${1}" -}}
{{- $parts := splitList "/" $repo -}}
{{- $name := regexReplaceAll `^-+|-+$` (regexReplaceAll `[^a-z0-9]+` (lower (last $parts)) "-") "" -}}
{{- $owner := ternary (regexReplaceAll `^-+|-+$` (regexReplaceAll `[^a-z0-9]+` (lower (first $parts)) "-") "") "" (gt (len $parts) 1) -}}
{{- if and $owner $name -}}
{{- printf "%s_%s" $owner $name | trunc 120 -}}
{{- else if $name -}}
{{- $name | trunc 120 -}}
{{- else -}}
{{- $owner | trunc 120 -}}
{{- end -}}
{{- end -}}
{{- end -}}
