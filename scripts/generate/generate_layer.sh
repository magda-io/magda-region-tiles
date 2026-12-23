#!/usr/bin/env bash
# Generate one region layer from an ABS GeoPackage: the region file
# (<out>/regions/<LAYER>.ndjson, used by the MAGDA region index) and the
# static tile tree (<out>/tiles/<LAYER>/<z>/<x>/<y>.pbf, the input of
# build_archives.sh).
#
# It repeats the steps and options of boundary-tiles
# (https://github.com/magda-io/boundary-tiles, magda branch), which made the
# other layers.
#
# Usage: generate_layer.sh <file.gpkg | file.zip> <gpkg-layer> <LAYER> <out>
set -euo pipefail

SRC=$1
GPKG_LAYER=$2
LAYER=$3
OUT=$4

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

case "$SRC" in
*.zip)
  unzip -q -j "$SRC" '*.gpkg' -d "$WORK"
  SRC=$(ls "$WORK"/*.gpkg)
  ;;
esac

if [ -e "$OUT/tiles/$LAYER" ]; then
  echo "$OUT/tiles/$LAYER already exists" >&2
  exit 1
fi
mkdir -p "$OUT/regions" "$OUT/tiles"

ogr2ogr -t_srs EPSG:4326 -f GeoJSON /vsistdout/ "$SRC" "$GPKG_LAYER" |
  node "$(dirname "$0")/add_fid.js" >"$OUT/regions/$LAYER.ndjson"

tippecanoe --layer="$LAYER" --force --output-to-directory="$OUT/tiles/$LAYER" \
  --no-tile-compression --no-tile-size-limit --read-parallel \
  --simplify-only-low-zooms --full-detail=20 --minimum-zoom=0 --maximum-zoom=12 \
  "$OUT/regions/$LAYER.ndjson"
