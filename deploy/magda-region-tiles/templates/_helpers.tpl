{{/*
  Martin configuration rendered from the values.
  Sources ending in `.mbtiles` go to the `mbtiles` section; all others to `pmtiles`.
*/}}
{{- define "magda.regionTiles.martinConfig" -}}
{{- $pmtiles := dict }}
{{- $mbtiles := dict }}
{{- range $id, $path := .Values.sources }}
{{- if not (regexMatch "^[A-Za-z0-9_-]+$" $id) }}
{{- fail (printf "region-tiles: source ID %q may only contain letters, digits, `_` and `-`" $id) }}
{{- end }}
{{- if has $id (list "_" "catalog" "config" "font" "health" "help" "index" "manifest" "metrics" "ogc" "refresh" "reload" "sprite" "status" "style" "sdf_sprite" "cache") }}
{{- fail (printf "region-tiles: source ID %q is reserved by Martin" $id) }}
{{- end }}
{{- if hasSuffix ".mbtiles" $path }}
{{- $_ := set $mbtiles $id $path }}
{{- else }}
{{- $_ := set $pmtiles $id $path }}
{{- end }}
{{- end -}}
listen_addresses: {{ printf "0.0.0.0:%v" .Values.service.targetPort | quote }}
web_ui: disable
cors: false
on_invalid: abort
preferred_encoding: gzip
convert_to_mlt: disabled
worker_processes: {{ .Values.workerProcesses | int }}
keep_alive: {{ .Values.keepAliveSeconds | int }}
shutdown_timeout: {{ .Values.shutdownTimeoutSeconds | int }}
cache_control: {{ .Values.cacheControl | quote }}
cache:
  size_mb: {{ .Values.cache.sizeMb | int }}
{{- if $pmtiles }}
pmtiles:
  {{- if ne (.Values.cache.pmtilesDirectorySizeMb | toString) "" }}
  directory_cache:
    size_mb: {{ .Values.cache.pmtilesDirectorySizeMb | int }}
  {{- end }}
  sources:
    {{- range $id, $path := $pmtiles }}
    {{ $id }}: {{ $path | quote }}
    {{- end }}
{{- end }}
{{- if $mbtiles }}
mbtiles:
  sources:
    {{- range $id, $path := $mbtiles }}
    {{ $id }}: {{ $path | quote }}
    {{- end }}
{{- end }}
{{- end -}}
