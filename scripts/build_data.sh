#!/usr/bin/env bash
# Build the tile data from the ABS downloads: get the source files
# (config/sources.json), generate the layers in a container with pinned
# GDAL and tippecanoe versions, then pack and validate the archives.
#
# Usage: scripts/build_data.sh <out-dir> [LAYER...]
#
# With layer names, only those layers are built; the archives and
# inventories of the others must already be in <out-dir>.
#
# Writes <out-dir>/pmtiles (archives and SHA256SUMS), <out-dir>/manifest.json
# and <out-dir>/regions (the files for a magda-regions release).
# Source files are kept in <out-dir>/source: a file that is already there
# with the right checksum isn't downloaded again.
#
# Needs: docker, curl, python3, and the pinned `pmtiles` CLI on PATH.
set -euo pipefail

mkdir -p "$1"
OUT=$(cd "$1" && pwd)
shift
HERE=$(cd "$(dirname "$0")" && pwd)
SOURCES="$HERE/../config/sources.json"
IMAGE=region-tilegen

query() { python3 -c "import json,sys;d=json.load(open(sys.argv[1]));print(eval(sys.argv[2]))" "$SOURCES" "$1"; }
sha256() { python3 -c "import hashlib,sys;h=hashlib.sha256();[h.update(b) for b in iter(lambda:sys.stdin.buffer.read(1<<20),b'')];print(h.hexdigest())" <"$1"; }

LAYERS=${*:-$(query "' '.join(d['layers'])")}

mkdir -p "$OUT/source" "$OUT/tiles" "$OUT/regions"

echo "== source files"
for file in $(for l in $LAYERS; do query "d['layers']['$l']['file']"; done | sort -u); do
  want=$(query "d['files']['$file']['sha256']")
  if [ ! -f "$OUT/source/$file" ] || [ "$(sha256 "$OUT/source/$file")" != "$want" ]; then
    curl -fSL --retry 5 --retry-all-errors -sS -o "$OUT/source/$file" "$(query "d['files']['$file']['url']")"
  fi
  if [ "$(sha256 "$OUT/source/$file")" != "$want" ]; then
    echo "$file doesn't match its checksum in config/sources.json" >&2
    exit 1
  fi
  echo "$file"
done

echo "== generate"
docker build -q -t "$IMAGE" "$HERE/generate"
for l in $LAYERS; do
  start=$(date +%s)
  rm -rf "${OUT:?}/tiles/$l"
  # The container writes to its own disk, and the result is copied out: writing
  # 140,000 small files per layer through a bind mount is very slow on macOS.
  container="$IMAGE-$l-$$"
  if ! docker run --name "$container" -v "$OUT/source:/src:ro" "$IMAGE" \
    "/src/$(query "d['layers']['$l']['file']")" "$(query "d['layers']['$l']['table']")" "$l" /out >"$OUT/$l.log" 2>&1; then
    tail -20 "$OUT/$l.log" >&2
    docker rm "$container" >/dev/null
    exit 1
  fi
  docker cp -q "$container:/out/regions/$l.ndjson" "$OUT/regions/$l.ndjson"
  docker cp -q "$container:/out/tiles/$l" "$OUT/tiles/$l"
  docker rm "$container" >/dev/null
  echo "$l $(($(date +%s) - start))s"
done

# shellcheck disable=SC2086
"$HERE/build_archives.sh" "$OUT/tiles" "$OUT" $LAYERS
