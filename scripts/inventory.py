#!/usr/bin/env python3
"""Inventory a static XYZ tile tree: <root>/<LAYER>/<z>/<x>/<y>.pbf

For each layer it writes:

  <out>/<LAYER>.tiles.tsv   one line per tile: z, x, y, bytes, sha256 (sorted)
  <out>/<LAYER>.json        counts per zoom, coordinate ranges, sizes,
                            encoding, schema of a decoded sample, digests

and a combined <out>/summary.json. It only reads the source tree.

The sha256 of each tile is over the bytes as stored. The tsv digest
(`tiles_tsv_sha256`) identifies the whole coordinate set plus content,
so two trees or archives with the same digest hold identical tiles.

Usage: inventory.py <root> <out> [--layers A,B] [--schema-sample N] [--jobs N]
"""

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import mvt


def scan_layer(root, layer, schema_sample):
    base = os.path.join(root, layer)
    started = time.time()
    tiles = []
    dirs = 0
    other_files = []
    logical = 0
    allocated = 0
    gzip_tiles = 0
    empty_tiles = 0
    schema = {}
    layer_names = {}
    geom_types = {}
    features_sampled = 0
    tiles_decoded = 0
    decode_errors = []
    feature_ids = {"with_id": 0, "without_id": 0}
    sample_counter = 0

    for dirpath, dirnames, filenames in os.walk(base):
        dirs += len(dirnames)
        rel = os.path.relpath(dirpath, base)
        parts = [] if rel == "." else rel.split(os.sep)
        for fn in filenames:
            path = os.path.join(dirpath, fn)
            st = os.lstat(path)
            logical += st.st_size
            allocated += st.st_blocks * 512
            if len(parts) != 2 or not fn.endswith(".pbf"):
                other_files.append(
                    {"path": os.path.relpath(path, base), "bytes": st.st_size}
                )
                continue
            z, x = int(parts[0]), int(parts[1])
            y = int(fn[: -len(".pbf")])
            with open(path, "rb") as f:
                data = f.read()
            if not data:
                empty_tiles += 1
            if mvt.is_gzip(data):
                gzip_tiles += 1
            digest = hashlib.sha256(data).hexdigest()
            tiles.append((z, x, y, len(data), digest))

            sample_counter += 1
            if data and (z <= 5 or sample_counter % schema_sample == 0):
                try:
                    decoded = mvt.decode(data)
                except Exception as e:  # noqa: BLE001 - report and continue
                    decode_errors.append("%d/%d/%d: %s" % (z, x, y, e))
                    continue
                tiles_decoded += 1
                for lyr in decoded:
                    layer_names[lyr["name"]] = layer_names.get(lyr["name"], 0) + 1
                    for feat in lyr["features"]:
                        features_sampled += 1
                        geom_types[feat["type"]] = geom_types.get(feat["type"], 0) + 1
                        if feat["id"] is None:
                            feature_ids["without_id"] += 1
                        else:
                            feature_ids["with_id"] += 1
                        for k, (vtype, _v) in feat["properties"].items():
                            schema.setdefault(k, {})
                            schema[k][vtype] = schema[k].get(vtype, 0) + 1

    tiles.sort()
    zooms = {}
    for z, x, y, size, _d in tiles:
        zs = zooms.setdefault(
            z,
            {
                "tiles": 0,
                "bytes": 0,
                "x_min": x,
                "x_max": x,
                "y_min": y,
                "y_max": y,
                "max_tile_bytes": 0,
            },
        )
        zs["tiles"] += 1
        zs["bytes"] += size
        zs["x_min"] = min(zs["x_min"], x)
        zs["x_max"] = max(zs["x_max"], x)
        zs["y_min"] = min(zs["y_min"], y)
        zs["y_max"] = max(zs["y_max"], y)
        zs["max_tile_bytes"] = max(zs["max_tile_bytes"], size)

    largest = sorted(tiles, key=lambda t: -t[3])[:20]
    return {
        "layer": layer,
        "tiles": tiles,
        "summary": {
            "layer": layer,
            "tile_files": len(tiles),
            "directories": dirs + 1,
            "other_files": other_files,
            "logical_bytes": logical,
            "tile_bytes": sum(t[3] for t in tiles),
            "allocated_bytes": allocated,
            "gzip_tiles": gzip_tiles,
            "empty_tiles": empty_tiles,
            "min_zoom": min(zooms) if zooms else None,
            "max_zoom": max(zooms) if zooms else None,
            "zooms": {str(z): zooms[z] for z in sorted(zooms)},
            "largest_tiles": [
                {"z": z, "x": x, "y": y, "bytes": s} for z, x, y, s, _d in largest
            ],
            "schema_sample": {
                "tiles_decoded": tiles_decoded,
                "features": features_sampled,
                "mvt_layers": layer_names,
                "geometry_types": geom_types,
                "feature_ids": feature_ids,
                "properties": {k: schema[k] for k in sorted(schema)},
                "decode_errors": decode_errors[:20],
                "decode_error_count": len(decode_errors),
            },
            "scan_seconds": round(time.time() - started, 1),
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("root")
    ap.add_argument("out")
    ap.add_argument("--layers", help="comma-separated layer folders (default: all)")
    ap.add_argument("--schema-sample", type=int, default=50)
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()

    layers = (
        args.layers.split(",")
        if args.layers
        else sorted(
            d for d in os.listdir(args.root) if os.path.isdir(os.path.join(args.root, d))
        )
    )
    os.makedirs(args.out, exist_ok=True)
    totals = {
        "tile_files": 0,
        "directories": 1,
        "other_files": 0,
        "logical_bytes": 0,
        "allocated_bytes": 0,
    }
    layer_summaries = {}
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        futures = [
            pool.submit(scan_layer, args.root, l, args.schema_sample) for l in layers
        ]
        for fut in futures:
            res = fut.result()
            layer = res["layer"]
            tsv_path = os.path.join(args.out, layer + ".tiles.tsv")
            h = hashlib.sha256()
            with open(tsv_path, "w") as f:
                for z, x, y, size, digest in res["tiles"]:
                    line = "%d\t%d\t%d\t%d\t%s\n" % (z, x, y, size, digest)
                    f.write(line)
                    h.update(line.encode())
            summary = res["summary"]
            summary["tiles_tsv_sha256"] = h.hexdigest()
            with open(os.path.join(args.out, layer + ".json"), "w") as f:
                json.dump(summary, f, indent=2)
            layer_summaries[layer] = summary
            totals["tile_files"] += summary["tile_files"]
            totals["directories"] += summary["directories"]
            totals["other_files"] += len(summary["other_files"])
            totals["logical_bytes"] += summary["logical_bytes"]
            totals["allocated_bytes"] += summary["allocated_bytes"]
            print(
                "%-10s %8d tiles %12d bytes z%s-%s %6.1fs"
                % (
                    layer,
                    summary["tile_files"],
                    summary["tile_bytes"],
                    summary["min_zoom"],
                    summary["max_zoom"],
                    summary["scan_seconds"],
                ),
                file=sys.stderr,
            )
    totals["entries_including_directories"] = (
        totals["tile_files"] + totals["other_files"] + totals["directories"]
    )
    out = {
        "root": os.path.abspath(args.root),
        "layers": layers,
        "totals": totals,
        "per_layer": {
            l: {
                k: layer_summaries[l][k]
                for k in (
                    "tile_files",
                    "directories",
                    "logical_bytes",
                    "tile_bytes",
                    "allocated_bytes",
                    "gzip_tiles",
                    "empty_tiles",
                    "min_zoom",
                    "max_zoom",
                    "tiles_tsv_sha256",
                )
            }
            for l in layers
        },
    }
    with open(os.path.join(args.out, "summary.json"), "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out["totals"], indent=2))


if __name__ == "__main__":
    main()
