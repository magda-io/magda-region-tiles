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

mkdir -p "$OUT/inventory" "$OUT/mbtiles" "$OUT/pmtiles"

echo "== inventory"
python3 "$HERE/inventory.py" "$ROOT" "$OUT/inventory" --layers "${PACK// /,}"

echo "== pack"
for l in $PACK; do
  attribution=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['sources'][sys.argv[2]]['attribution'])" "$TILESETS" "$l")
  description=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['sources'][sys.argv[2]]['description'])" "$TILESETS" "$l")
  version=$(python3 -c "import json,sys;print(json.load(open(sys.argv[1]))['dataVersion'])" "$TILESETS")
  python3 "$HERE/import_existing_tiles.py" "$ROOT" "$OUT/inventory" "$l" "$OUT/mbtiles/$l.mbtiles" \
    --compression gzip --attribution "$attribution" --description "$description" --version "$version" &
done
wait

echo "== convert to PMTiles"
for l in $PACK; do
  pmtiles convert "$OUT/mbtiles/$l.mbtiles" "$OUT/pmtiles/$l.pmtiles" >"$OUT/pmtiles/$l.log" 2>&1 &
done
wait

echo "== validate"
python3 "$HERE/validate_tiles.py" "$OUT/inventory" "$OUT"/pmtiles/*.pmtiles --report "$OUT/validate-pmtiles.json"

echo "== manifest"
python3 "$HERE/make_manifest.py" "$TILESETS" "$OUT/inventory" "$OUT/pmtiles" "$OUT/manifest.json" \
  --tool "pmtiles=$PMTILES_VERSION" --tool "import_existing_tiles=$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || echo unknown)"
(cd "$OUT/pmtiles" && shasum -a 256 *.pmtiles > SHA256SUMS)
echo "done: $OUT/pmtiles, $OUT/manifest.json"
