#!/usr/bin/env python3
"""Build repeatable tile request corpora from the inventory.

Each corpus is a text file of "<LAYER>/<z>/<x>/<y>" paths (no suffix);
the load script adds the server's base URL and suffix. A fixed seed makes
the corpora identical for every server.

  browse   region-panel sessions: one layer, a focus point, a 4x3 tile
           viewport at each zoom 4-12 (includes missing/ocean tiles)
  random   existing tiles drawn uniformly from all layers and zooms
  hot      z0-6 tiles of all layers (popular national views)
  largest  the 20 largest tiles of each layer
  missing  in-bounds z10-12 coordinates with no tile (ocean areas)

Usage: make_corpus.py <inventory-dir> <out-dir> [--size N] [--seed S]
"""

import argparse
import os
import random


def load(inv_dir):
    layers = {}
    for f in sorted(os.listdir(inv_dir)):
        if f.endswith(".tiles.tsv"):
            layer = f[: -len(".tiles.tsv")]
            tiles = []
            with open(os.path.join(inv_dir, f)) as fh:
                for line in fh:
                    z, x, y, size, _ = line.split("\t")
                    tiles.append((int(z), int(x), int(y), int(size)))
            layers[layer] = tiles
    return layers


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inventory")
    ap.add_argument("out")
    ap.add_argument("--size", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=4092)
    args = ap.parse_args()
    rnd = random.Random(args.seed)
    layers = load(args.inventory)
    names = sorted(layers)
    existing = {l: {(z, x, y) for z, x, y, _ in t} for l, t in layers.items()}
    os.makedirs(args.out, exist_ok=True)

    def write(name, paths):
        with open(os.path.join(args.out, name + ".txt"), "w") as f:
            for p in paths:
                f.write(p + "\n")
        print("%-8s %6d requests" % (name, len(paths)))

    # browse: zoom in from 4 to 12 on a focus inside the layer's z12 tiles.
    browse = []
    z12 = {l: [(x, y) for z, x, y, _ in layers[l] if z == 12] for l in names}
    while len(browse) < args.size:
        layer = rnd.choice(names)
        fx, fy = rnd.choice(z12[layer])
        for z in range(4, 13):
            cx, cy = fx >> (12 - z), fy >> (12 - z)
            for dy in (-1, 0, 1):
                for dx in (-2, -1, 0, 1):
                    browse.append("%s/%d/%d/%d" % (layer, z, cx + dx, cy + dy))
    write("browse", browse[: args.size])

    all_tiles = [(l, z, x, y) for l in names for z, x, y, _ in layers[l]]
    write(
        "random",
        ["%s/%d/%d/%d" % t for t in (rnd.choice(all_tiles) for _ in range(args.size))],
    )

    hot = ["%s/%d/%d/%d" % (l, z, x, y) for l in names for z, x, y, _ in layers[l] if z <= 6]
    write("hot", hot)

    largest = []
    for l in names:
        for z, x, y, _ in sorted(layers[l], key=lambda t: -t[3])[:20]:
            largest.append("%s/%d/%d/%d" % (l, z, x, y))
    write("largest", largest)

    missing = []
    while len(missing) < 2000:
        layer = rnd.choice(names)
        z = rnd.choice((10, 11, 12))
        zt = [(x, y) for zz, x, y, _ in layers[layer] if zz == z]
        xs = [x for x, _ in zt]
        ys = [y for _, y in zt]
        x = rnd.randint(min(xs), max(xs))
        y = rnd.randint(min(ys), max(ys))
        if (z, x, y) not in existing[layer]:
            missing.append("%s/%d/%d/%d" % (layer, z, x, y))
    write("missing", missing)


if __name__ == "__main__":
    main()
