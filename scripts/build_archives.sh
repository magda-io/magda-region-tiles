#!/usr/bin/env bash
# Pack the existing static region tiles into release archives, offline.
#
# Reads a static XYZ tree (<root>/<LAYER>/<z>/<x>/<y>.pbf, read-only),
# takes an inventory, packs each layer into a gzip MBTiles archive (no
# re-tiling), converts it to PMTiles, checks every tile of every archive
# against the inventory, and writes the release manifest.
#
# Usage: scripts/build_archives.sh <static-root> <out-dir> [LAYER...]
#
# With layer names, only those layers are packed from <static-root>; the
# other archives and inventories must already be in <out-dir>.
#
# Needs: python3, and the pinned `pmtiles` CLI on PATH (see PMTILES_VERSION).
set -euo pipefail

ROOT=$1
OUT=$2
shift 2
HERE=$(cd "$(dirname "$0")" && pwd)
PMTILES_VERSION=1.31.2
TILESETS="$HERE/../config/tilesets.json"
LAYERS=$(python3 -c "import json,sys;print(' '.join(json.load(open(sys.argv[1]))['sources']))" "$TILESETS")
PACK=${*:-$LAYERS}

if ! pmtiles version 2>/dev/null | grep -q "^pmtiles $PMTILES_VERSION,"; then
  echo "pmtiles $PMTILES_VERSION is required on PATH" >&2
  exit 1
fi

# Run in the background with `run NAME command...`, then `wait_all`. A plain
# `wait` returns 0 even if a job failed.
JOBS=()
run() {
  local name=$1
  shift
  "$@" &
  JOBS+=("$!:$name")
}
wait_all() {
  local job failed=0
  for job in "${JOBS[@]}"; do
    if ! wait "${job%%:*}"; then
      echo "failed: ${job#*:}" >&2
      failed=1
    fi
  done
  JOBS=()
  return "$failed"
}
# Removes the old archive first, so it can't pass for a new one.
convert() {
  rm -f "$OUT/pmtiles/$1.pmtiles"
  pmtiles convert "$OUT/mbtiles/$1.mbtiles" "$OUT/pmtiles/$1.pmtiles" >"$OUT/pmtiles/$1.log" 2>&1 ||
    { tail -5 "$OUT/pmtiles/$1.log" >&2; return 1; }
}

mkdir -p "$OUT/inventory" "$OUT/mbtiles" "$OUT/pmtiles"

echo "== inventory"
python3 "$HERE/inventory.py" "$ROOT" "$OUT/inventory" --layers "${PACK// /,}"

echo "== pack"
# Written again at the end: a failed build has no manifest or checksums.
rm -f "$OUT/manifest.json" "$OUT/pmtiles/SHA256SUMS"
for l in $PACK; do
  attribution=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['sources'][sys.argv[2]]['attribution'])" "$TILESETS" "$l")
  description=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['sources'][sys.argv[2]]['description'])" "$TILESETS" "$l")
  version=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['dataVersion'])" "$TILESETS")
  run "pack $l" python3 "$HERE/import_existing_tiles.py" "$ROOT" "$OUT/inventory" "$l" "$OUT/mbtiles/$l.mbtiles" \
    --compression gzip --attribution "$attribution" --description "$description" --version "$version"
done
wait_all

echo "== convert to PMTiles"
for l in $PACK; do
  run "convert $l" convert "$l"
done
wait_all

echo "== validate"
python3 "$HERE/validate_tiles.py" "$OUT/inventory" "$OUT"/pmtiles/*.pmtiles --report "$OUT/validate-pmtiles.json"

echo "== manifest"
python3 "$HERE/make_manifest.py" "$TILESETS" "$OUT/inventory" "$OUT/pmtiles" "$OUT/manifest.json" \
  --tool "pmtiles=$PMTILES_VERSION" --tool "import_existing_tiles=$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo unknown)"
(cd "$OUT/pmtiles" && shasum -a 256 *.pmtiles > SHA256SUMS)
echo "done: $OUT/pmtiles, $OUT/manifest.json"
