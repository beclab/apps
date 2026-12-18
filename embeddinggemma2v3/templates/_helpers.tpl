{{- /* embeddinggemma2v3.gpuMiB: normalize GPU memory to bare MiB for HAMi gpumem. */ -}}
{{- define "embeddinggemma2v3.gpuMiB" -}}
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

{{- /* Olares GPU mode: cpu | intel | nvidia | nvidia-gb10 */ -}}
{{- define "embeddinggemma2v3.gpuType" -}}
{{- $gpuObj := .Values.GPU | default dict -}}
{{- $gpuType := .Values.gpu | default "" -}}
{{- if not $gpuType -}}
{{- $gpuType = $gpuObj.Type | default "cpu" -}}
{{- end -}}
{{- $gpuType -}}
{{- end -}}

{{- define "embeddinggemma2v3.embedTag" -}}4e80c4e{{- end -}}
{{- define "embeddinggemma2v3.embedTagGpu" -}}fcc4400{{- end -}}
{{- define "embeddinggemma2v3.llmInitTag" -}}v1.7.31{{- end -}}
{{- define "embeddinggemma2v3.unifiedRepo" -}}onnx-community/embeddinggemma-2-ONNX{{- end -}}
{{- define "embeddinggemma2v3.modelRevision" -}}main{{- end -}}
{{- define "embeddinggemma2v3.logicalModelName" -}}embeddinggemma-2{{- end -}}

{{- /* intel → OpenVINO subdir; all other modes → ONNX subdir */ -}}
{{- define "embeddinggemma2v3.useOpenVino" -}}
{{- eq (include "embeddinggemma2v3.gpuType" .) "intel" -}}
{{- end -}}

{{- define "embeddinggemma2v3.modelId" -}}
embeddinggemma-2
{{- end -}}

{{- define "embeddinggemma2v3.modelSource" -}}
{{- $repo := include "embeddinggemma2v3.unifiedRepo" . -}}
{{- $rev := include "embeddinggemma2v3.modelRevision" . -}}
hf://{{ $repo }} --revision {{ $rev }} --include onnx/model.onnx --include onnx/model.onnx_data --include onnx/vision_encoder.onnx --include onnx/vision_encoder.onnx_data --include onnx/audio_encoder.onnx --include onnx/audio_encoder.onnx_data --include onnx/model_quantized.onnx --include onnx/model_quantized.onnx_data --include onnx/vision_encoder_quantized.onnx --include onnx/vision_encoder_quantized.onnx_data --include onnx/audio_encoder_quantized.onnx --include onnx/audio_encoder_quantized.onnx_data --include tokenizer.json --include tokenizer_config.json --include preprocessor_config.json --include config.json --include config_sentence_transformers.json --include chat_template.jinja
{{- end -}}