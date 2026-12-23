#!/usr/bin/env python3
"""Write the release manifest (data/manifest.json) for a set of archives.

Per source it records the source ID, description, boundary version,
publisher, licence and attribution (config/tilesets.json), the tile
scheme and zoom range, the original static tiles (tile count, bytes,
per-zoom counts and coordinate ranges, digest of the sorted
"z x y bytes sha256" inventory lines, property schema of a decoded
sample, tippecanoe generator options) and the archive (file name, bytes,
sha256, tile compression, addressed/unique tile counts), plus the tool
versions used.

Usage: make_manifest.py <tilesets.json> <inventory-dir> <archive-dir>
           <out.json> [--tool NAME=VERSION ...]
"""

import argparse
import hashlib
import json
import os
import sqlite3

import validate_tiles


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def archive_info(path):
    info = {
        "file": os.path.basename(path),
        "bytes": os.path.getsize(path),
        "sha256": sha256_file(path),
    }
    if path.endswith(".pmtiles"):
        with open(path, "rb") as f:
            h = validate_tiles.read_pmtiles_header(f)
        info.update(
            {
                "format": "pmtiles",
                "tile_compression": validate_tiles.COMPRESSION[h["tile_compression"]],
                "addressed_tiles": h["addressed_tiles"],
                "tile_entries": h["tile_entries"],
                "unique_tiles": h["tile_contents"],
            }
        )
    else:
        db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        info["format"] = "mbtiles"
        info["addressed_tiles"] = db.execute("SELECT count(*) FROM tiles").fetchone()[0]
        db.close()
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tilesets")
    ap.add_argument("inventory")
    ap.add_argument("archives")
    ap.add_argument("out")
    ap.add_argument("--tool", action="append", default=[])
    args = ap.parse_args()

    with open(args.tilesets) as f:
        cfg = json.load(f)
    fmt = cfg["tileFormat"]
    sources = {}
    for sid, meta in cfg["sources"].items():
        with open(os.path.join(args.inventory, sid + ".json")) as f:
            inv = json.load(f)
        schema = inv["schema_sample"]
        sources[sid] = dict(
            meta,
            scheme=cfg["defaults"]["scheme"],
            crs=cfg["defaults"]["crs"],
            minZoom=inv["min_zoom"],
            maxZoom=inv["max_zoom"],
            mvtLayer=sid,
            original={
                "format": "static XYZ tree <z>/<x>/<y>.pbf, uncompressed MVT",
                "tiles": inv["tile_files"],
                "tile_bytes": inv["tile_bytes"],
                "allocated_bytes_on_source_disk": inv["allocated_bytes"],
                "tiles_tsv_sha256": inv["tiles_tsv_sha256"],
                "zooms": {
                    z: {k: v for k, v in zs.items()} for z, zs in inv["zooms"].items()
                },
                "largest_tiles": inv["largest_tiles"][:5],
                "property_types": {
                    k: sorted(v) for k, v in schema["properties"].items()
                },
                "geometry_types": sorted(schema["geometry_types"]),
                "feature_ids": "none" if not schema["feature_ids"]["with_id"] else "present",
            },
            archive=archive_info(os.path.join(args.archives, "%s.%s" % (sid, fmt))),
        )
    manifest = {
        "dataVersion": cfg["dataVersion"],
        "tileFormat": fmt,
        "generator": cfg["defaults"]["generator"],
        "tools": dict(t.split("=", 1) for t in args.tool),
        "sources": sources,
    }
    with open(args.out, "w") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
