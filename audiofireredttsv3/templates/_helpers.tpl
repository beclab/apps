{{- /* llmbase.gpuMiB: 8Gi/8G/8192Mi/8192M/8192 -> a BARE MiB integer, since HAMi misreads a suffix. */ -}}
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

{{- define "firered.defaultArgs" -}}
--n-timesteps 10 --inference-cfg 2.0 --design-cfg 1.2 --speak-speed 1.0 --ref-min-seconds 3 --ref-max-seconds 30 --ref-max-mb 5 --design-min-chars 3 --design-max-chars 500 --shared-voice-dir /data/shared-voices
{{- end -}}
