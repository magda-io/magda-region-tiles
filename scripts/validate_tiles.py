#!/usr/bin/env python3
"""Check that MBTiles or PMTiles archives hold exactly the inventoried tiles.

For each archive it reads every tile, converts its coordinate to XYZ,
removes gzip transport compression and compares the sha256 with the
inventory made from the original static tree (inventory.py). It fails if
any tile is missing, extra or different, and checks the metadata (source
ID, zoom range, vector layer) and the MVT layer name of a decoded sample.

Usage:
  validate_tiles.py <inventory-dir | manifest.json> <archive> [<archive> ...]
      [--report out.json]

With a manifest (data/manifest.json) instead of the full inventory, it
compares the digest of the sorted "z x y bytes sha256" lines with the
manifest's `tiles_tsv_sha256` for the source, and the archive's sha256.

The layer (source ID) is the archive's file name without its extension.
"""

import argparse
import gzip
import hashlib
import json
import os
import sqlite3
import struct
import sys

import mvt

COMPRESSION = {0: "unknown", 1: "none", 2: "gzip", 3: "brotli", 4: "zstd"}


# --- PMTiles v3 reader -----------------------------------------------------


def _rotate(n, x, y, rx, ry):
    if ry == 0:
        if rx == 1:
            x = n - 1 - x
            y = n - 1 - y
        x, y = y, x
    return x, y


def tileid_to_zxy(tile_id):
    acc = 0
    for z in range(32):
        num_tiles = 1 << (2 * z)
        if acc + num_tiles > tile_id:
            t = tile_id - acc
            x = y = 0
            s = 1
            n = 1 << z
            while s < n:
                rx = 1 & (t // 2)
                ry = 1 & (t ^ rx)
                x, y = _rotate(s, x, y, rx, ry)
                x += s * rx
                y += s * ry
                t //= 4
                s *= 2
            return z, x, y
        acc += num_tiles
    raise ValueError("tile id out of range")


def _varint(buf, pos):
    result = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def _decompress(data, compression):
    if compression == 2:
        return gzip.decompress(data)
    if compression in (0, 1):
        return data
    raise ValueError("unsupported compression %s" % COMPRESSION.get(compression))


def _directory(buf):
    pos = 0
    n, pos = _varint(buf, pos)
    ids = []
    last = 0
    for _ in range(n):
        d, pos = _varint(buf, pos)
        last += d
        ids.append(last)
    runs = []
    for _ in range(n):
        v, pos = _varint(buf, pos)
        runs.append(v)
    lengths = []
    for _ in range(n):
        v, pos = _varint(buf, pos)
        lengths.append(v)
    offsets = []
    for i in range(n):
        v, pos = _varint(buf, pos)
        if v == 0 and i > 0:
            offsets.append(offsets[i - 1] + lengths[i - 1])
        else:
            offsets.append(v - 1)
    return list(zip(ids, runs, offsets, lengths))


def read_pmtiles_header(f):
    f.seek(0)
    h = f.read(127)
    if h[:7] != b"PMTiles" or h[7] != 3:
        raise ValueError("not a PMTiles v3 archive")
    u = struct.unpack("<11Q", h[8:96])
    keys = (
        "root_offset",
        "root_length",
        "metadata_offset",
        "metadata_length",
        "leaf_offset",
        "leaf_length",
        "data_offset",
        "data_length",
        "addressed_tiles",
        "tile_entries",
        "tile_contents",
    )
    header = dict(zip(keys, u))
    header.update(
        {
            "clustered": h[96],
            "internal_compression": h[97],
            "tile_compression": h[98],
            "tile_type": h[99],
            "min_zoom": h[100],
            "max_zoom": h[101],
        }
    )
    return header


def iter_pmtiles(path):
    """Yield (z, x, y, data, transport_compression) for every addressed tile."""
    with open(path, "rb") as f:
        h = read_pmtiles_header(f)

        def read(offset, length):
            f.seek(offset)
            return f.read(length)

        def walk(dir_offset, dir_length):
            raw = read(dir_offset, dir_length)
            for tile_id, run, offset, length in _directory(
                _decompress(raw, h["internal_compression"])
            ):
                if run == 0:
                    yield from walk(h["leaf_offset"] + offset, length)
                    continue
                data = read(h["data_offset"] + offset, length)
                for i in range(run):
                    z, x, y = tileid_to_zxy(tile_id + i)
                    yield z, x, y, data

        for z, x, y, data in walk(h["root_offset"], h["root_length"]):
            yield z, x, y, data


def pmtiles_metadata(path):
    with open(path, "rb") as f:
        h = read_pmtiles_header(f)
        f.seek(h["metadata_offset"])
        raw = f.read(h["metadata_length"])
    meta = json.loads(_decompress(raw, h["internal_compression"]))
    return h, meta


# --- MBTiles reader --------------------------------------------------------


def iter_mbtiles(path):
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    for z, col, row, data in db.execute(
        "SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles"
    ):
        yield z, col, (1 << z) - 1 - row, data
    db.close()


def mbtiles_metadata(path):
    db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    meta = dict(db.execute("SELECT name, value FROM metadata"))
    db.close()
    if "json" in meta:
        meta.update(json.loads(meta["json"]))
    return meta


# --- checks ----------------------------------------------------------------


def load_inventory(inv_dir, layer):
    expected = {}
    with open(os.path.join(inv_dir, layer + ".tiles.tsv")) as f:
        for line in f:
            z, x, y, size, digest = line.rstrip("\n").split("\t")
            expected[(int(z), int(x), int(y))] = digest
    return expected


def validate(inv_dir, path, sample_every=500, manifest=None, content_only=False):
    layer, ext = os.path.splitext(os.path.basename(path))
    errors = []
    if manifest is not None:
        src = manifest["sources"].get(layer)
        if src is None:
            raise SystemExit("%s is not in the manifest" % layer)
        expected = None
    else:
        expected = load_inventory(inv_dir, layer)
    if ext == ".pmtiles":
        header, meta = pmtiles_metadata(path)
        tiles = iter_pmtiles(path)
        info = {
            "format": "pmtiles",
            "tile_compression": COMPRESSION.get(header["tile_compression"]),
            "addressed_tiles": header["addressed_tiles"],
            "tile_entries": header["tile_entries"],
            "tile_contents": header["tile_contents"],
            "min_zoom": header["min_zoom"],
            "max_zoom": header["max_zoom"],
        }
        if header["tile_type"] != 1:
            errors.append("tile type is not MVT")
    elif ext == ".mbtiles":
        meta = mbtiles_metadata(path)
        tiles = iter_mbtiles(path)
        info = {
            "format": "mbtiles",
            "min_zoom": int(meta.get("minzoom", -1)),
            "max_zoom": int(meta.get("maxzoom", -1)),
        }
        if meta.get("format") != "pbf":
            errors.append("metadata format is %r, not pbf" % meta.get("format"))
    else:
        raise SystemExit("unknown archive type: %s" % path)

    if meta.get("name") != layer:
        errors.append("metadata name %r != %r" % (meta.get("name"), layer))
    layer_ids = [v.get("id") for v in meta.get("vector_layers", [])]
    if layer_ids != [layer]:
        errors.append("vector_layers %r != [%r]" % (layer_ids, layer))
    if (info["min_zoom"], info["max_zoom"]) != (0, 12):
        errors.append("zoom range %s-%s" % (info["min_zoom"], info["max_zoom"]))

    if expected is None:
        if content_only:
            src = dict(src, archive={})
        return validate_digest(path, layer, src, tiles, info, errors, sample_every)

    seen = 0
    gzip_tiles = 0
    missing_or_diff = 0
    extra = 0
    duplicates = 0
    found = set()
    sampled = 0
    for z, x, y, data in tiles:
        seen += 1
        if mvt.is_gzip(data):
            gzip_tiles += 1
        raw = mvt.maybe_gunzip(data)
        key = (z, x, y)
        if key in found:
            duplicates += 1
            continue
        found.add(key)
        want = expected.get(key)
        if want is None:
            extra += 1
            if extra <= 5:
                errors.append("extra tile %d/%d/%d" % key)
            continue
        if hashlib.sha256(raw).hexdigest() != want:
            missing_or_diff += 1
            if missing_or_diff <= 5:
                errors.append("content differs %d/%d/%d" % key)
        if seen % sample_every == 0 or z <= 2:
            sampled += 1
            names = [l["name"] for l in mvt.decode(raw)]
            if names != [layer]:
                errors.append("MVT layers %r at %d/%d/%d" % ((names,) + key))
    missing = len(set(expected) - found)
    if missing:
        errors.append("%d tiles missing" % missing)
    if missing_or_diff:
        errors.append("%d tiles differ" % missing_or_diff)
    if extra:
        errors.append("%d extra tiles" % extra)
    if duplicates:
        errors.append("%d duplicate coordinates" % duplicates)
    info.update(
        {
            "layer": layer,
            "path": path,
            "archive_bytes": os.path.getsize(path),
            "tiles_read": seen,
            "tiles_expected": len(expected),
            "gzip_tiles": gzip_tiles,
            "decoded_sample": sampled,
            "ok": not errors,
            "errors": errors,
        }
    )
    return info


def validate_digest(path, layer, src, tiles, info, errors, sample_every):
    """Compare the archive with the manifest's digest of the original tiles."""
    rows = []
    gzip_tiles = 0
    sampled = 0
    for n, (z, x, y, data) in enumerate(tiles):
        if mvt.is_gzip(data):
            gzip_tiles += 1
        raw = mvt.maybe_gunzip(data)
        rows.append((z, x, y, len(raw), hashlib.sha256(raw).hexdigest()))
        if n % sample_every == 0 or z <= 2:
            sampled += 1
            names = [l["name"] for l in mvt.decode(raw)]
            if names != [layer]:
                errors.append("MVT layers %r at %d/%d/%d" % (names, z, x, y))
    rows.sort()
    h = hashlib.sha256()
    for row in rows:
        h.update(("%d\t%d\t%d\t%d\t%s\n" % row).encode())
    expected = src["original"]
    if len(rows) != expected["tiles"]:
        errors.append("%d tiles, manifest has %d" % (len(rows), expected["tiles"]))
    if h.hexdigest() != expected["tiles_tsv_sha256"]:
        errors.append("tile set digest differs from the manifest")
    archive = src.get("archive", {})
    if archive.get("sha256"):
        with open(path, "rb") as f:
            digest = hashlib.sha256()
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != archive["sha256"]:
            errors.append("archive sha256 differs from the manifest")
    info.update(
        {
            "layer": layer,
            "path": path,
            "archive_bytes": os.path.getsize(path),
            "tiles_read": len(rows),
            "tiles_expected": expected["tiles"],
            "gzip_tiles": gzip_tiles,
            "decoded_sample": sampled,
            "ok": not errors,
            "errors": errors,
        }
    )
    return info


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("inventory", help="inventory dir, or a manifest.json")
    ap.add_argument("archives", nargs="+")
    ap.add_argument("--report")
    ap.add_argument(
        "--content-only",
        action="store_true",
        help="with a manifest: compare the tiles, not the archive checksums "
        "(another gzip library or metadata gives a different archive)",
    )
    args = ap.parse_args()
    manifest = None
    if args.inventory.endswith(".json"):
        with open(args.inventory) as f:
            manifest = json.load(f)
    results = []
    for path in args.archives:
        r = validate(
            args.inventory, path, manifest=manifest, content_only=args.content_only
        )
        results.append(r)
        print(
            "%-6s %-40s %8d/%-8d %s"
            % (
                "OK" if r["ok"] else "FAIL",
                path,
                r["tiles_read"],
                r["tiles_expected"],
                "; ".join(r["errors"]),
            ),
            file=sys.stderr,
        )
    if args.report:
        with open(args.report, "w") as f:
            json.dump(results, f, indent=2)
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    main()
