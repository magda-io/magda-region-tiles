#!/usr/bin/env python3
"""Pack one layer of a static XYZ tile tree into a flat MBTiles 1.3 archive.

The tiles are not re-tiled: each tile's bytes are copied as they are
(`--compression none`) or gzipped deterministically (`--compression gzip`,
level 9, no timestamp). Tiles that are gzipped already are never
compressed twice.

Rows use the TMS scheme the MBTiles spec requires:
tile_row = 2^z - 1 - y.

The tile list comes from the layer's inventory (`<LAYER>.tiles.tsv`, made
by inventory.py) and every tile read is checked against the sha256 there,
so the archive holds exactly the inventoried tiles.

Metadata comes from tippecanoe's `metadata.json` in the layer folder
(name, bounds, center, zooms, vector_layers, generator), plus the
attribution and description given on the command line.

Usage:
  import_existing_tiles.py <root> <inventory-dir> <layer> <out.mbtiles>
      [--compression gzip|none] [--attribution TEXT] [--description TEXT]
"""

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import sys

import mvt


def read_metadata(root, layer):
    path = os.path.join(root, layer, "metadata.json")
    with open(path) as f:
        return json.load(f)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root")
    ap.add_argument("inventory")
    ap.add_argument("layer")
    ap.add_argument("out")
    ap.add_argument("--compression", choices=["gzip", "none"], default="gzip")
    ap.add_argument("--attribution", default="")
    ap.add_argument("--description", default="")
    ap.add_argument("--version", default="1.0.0", help="tileset version metadata")
    args = ap.parse_args()

    src_meta = read_metadata(args.root, args.layer)
    tsv = os.path.join(args.inventory, args.layer + ".tiles.tsv")

    if os.path.exists(args.out):
        os.remove(args.out)
    db = sqlite3.connect(args.out)
    db.executescript(
        """
        PRAGMA page_size = 4096;
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        CREATE TABLE metadata (name TEXT NOT NULL PRIMARY KEY, value TEXT);
        CREATE TABLE tiles (
            zoom_level INTEGER NOT NULL,
            tile_column INTEGER NOT NULL,
            tile_row INTEGER NOT NULL,
            tile_data BLOB
        );
        CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row);
        """
    )

    count = 0
    raw_bytes = 0
    stored_bytes = 0
    batch = []
    with open(tsv) as f:
        for line in f:
            z, x, y, size, digest = line.rstrip("\n").split("\t")
            z, x, y, size = int(z), int(x), int(y), int(size)
            path = os.path.join(args.root, args.layer, str(z), str(x), "%d.pbf" % y)
            with open(path, "rb") as tf:
                data = tf.read()
            if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
                sys.exit("tile %d/%d/%d differs from the inventory" % (z, x, y))
            raw_bytes += len(data)
            if args.compression == "gzip" and not mvt.is_gzip(data):
                data = gzip.compress(data, compresslevel=9, mtime=0)
            elif args.compression == "none":
                data = mvt.maybe_gunzip(data)
            stored_bytes += len(data)
            batch.append((z, x, (1 << z) - 1 - y, data))
            count += 1
            if len(batch) >= 5000:
                db.executemany("INSERT INTO tiles VALUES (?, ?, ?, ?)", batch)
                batch = []
    if batch:
        db.executemany("INSERT INTO tiles VALUES (?, ?, ?, ?)", batch)

    vector_json = json.loads(src_meta["json"])
    # tilestats is large and optional; keep only vector_layers.
    vector_json = {"vector_layers": vector_json["vector_layers"]}
    meta = {
        "name": args.layer,
        "format": "pbf",
        "type": "overlay",
        "version": args.version,
        "description": args.description or args.layer,
        "attribution": args.attribution,
        "minzoom": src_meta["minzoom"],
        "maxzoom": src_meta["maxzoom"],
        "bounds": src_meta["bounds"],
        "center": src_meta["center"],
        "json": json.dumps(vector_json, separators=(",", ":")),
        "generator": src_meta.get("generator", ""),
        "generator_options": src_meta.get("generator_options", ""),
    }
    db.executemany(
        "INSERT INTO metadata VALUES (?, ?)", [(k, str(v)) for k, v in meta.items()]
    )
    db.commit()
    db.execute("ANALYZE")
    db.commit()
    db.close()
    print(
        json.dumps(
            {
                "layer": args.layer,
                "tiles": count,
                "source_bytes": raw_bytes,
                "stored_tile_bytes": stored_bytes,
                "archive_bytes": os.path.getsize(args.out),
                "compression": args.compression,
            }
        )
    )


if __name__ == "__main__":
    main()
