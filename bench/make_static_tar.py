#!/usr/bin/env python3
"""Write a static XYZ tile tree as a tar for the NGINX baseline image.

Only inventoried tiles are written (no metadata.json or .DS_Store), as
<LAYER>/<z>/<x>/<y>.pbf, or <y>.pbf.gz with --gzip (deterministic gzip,
level 9, for NGINX `gzip_static always`). Entries are owned by root with
fixed timestamps so the image layer is reproducible.

Usage: make_static_tar.py <root> <inventory-dir> <out.tar> [--gzip]
"""

import argparse
import gzip
import io
import os
import sys
import tarfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import mvt  # noqa: E402

MTIME = 1700000000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("inventory")
    ap.add_argument("out")
    ap.add_argument("--gzip", action="store_true")
    args = ap.parse_args()

    layers = sorted(
        f[: -len(".tiles.tsv")]
        for f in os.listdir(args.inventory)
        if f.endswith(".tiles.tsv")
    )
    seen_dirs = set()

    def add_dir(tar, name):
        if name in seen_dirs:
            return
        seen_dirs.add(name)
        info = tarfile.TarInfo(name)
        info.type = tarfile.DIRTYPE
        info.mode = 0o755
        info.mtime = MTIME
        tar.addfile(info)

    with tarfile.open(args.out, "w", format=tarfile.GNU_FORMAT) as tar:
        for layer in layers:
            add_dir(tar, layer)
            with open(os.path.join(args.inventory, layer + ".tiles.tsv")) as f:
                for line in f:
                    z, x, y = line.split("\t")[:3]
                    add_dir(tar, "%s/%s" % (layer, z))
                    add_dir(tar, "%s/%s/%s" % (layer, z, x))
                    src = os.path.join(args.root, layer, z, x, y + ".pbf")
                    with open(src, "rb") as tf:
                        data = tf.read()
                    name = "%s/%s/%s/%s.pbf" % (layer, z, x, y)
                    if args.gzip:
                        if not mvt.is_gzip(data):
                            data = gzip.compress(data, compresslevel=9, mtime=0)
                        name += ".gz"
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    info.mode = 0o644
                    info.mtime = MTIME
                    tar.addfile(info, io.BytesIO(data))
    print("wrote %s (%d dirs)" % (args.out, len(seen_dirs)))


if __name__ == "__main__":
    main()
