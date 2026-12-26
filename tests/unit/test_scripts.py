#!/usr/bin/env python3
"""Unit tests of the inventory, import, conversion and validation scripts.

They build a tiny static XYZ tree from the fixture tile, so they need no
real data. The PMTiles test runs when the `pmtiles` CLI is on PATH.

Usage: python3 tests/unit/test_scripts.py
"""

import gzip
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..")
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
import mvt  # noqa: E402
import validate_tiles  # noqa: E402

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "SA2_2021-12-3766-2459.pbf")
LAYER = "SA2_2021"
TILES = [(0, 0, 0), (1, 1, 1), (12, 3766, 2459), (12, 3767, 2459), (12, 3766, 2460)]


def run(*args):
    return subprocess.run(
        [sys.executable] + list(args), capture_output=True, text=True, check=False
    )


class ScriptsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIXTURE, "rb") as f:
            cls.tile = f.read()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.src = os.path.join(self.tmp, "src")
        self.inv = os.path.join(self.tmp, "inv")
        base = os.path.join(self.src, LAYER)
        for i, (z, x, y) in enumerate(TILES):
            d = os.path.join(base, str(z), str(x))
            os.makedirs(d, exist_ok=True)
            # 12/3766/2459 and 12/3767/2459 are identical, the others differ
            # (an extra top-level protobuf field that MVT readers ignore)
            same = (z, x, y) in ((12, 3766, 2459), (12, 3767, 2459))
            data = self.tile if same else self.tile + b"\x20" + bytes([i])
            with open(os.path.join(d, "%d.pbf" % y), "wb") as f:
                f.write(data)
        meta = {
            "name": "./mbtiles/%s/" % LAYER,
            "minzoom": "0",
            "maxzoom": "12",
            "center": "151,-34,12",
            "bounds": "96.8,-43.7,168.0,-9.1",
            "format": "pbf",
            "generator": "tippecanoe v2.55.0",
            "json": json.dumps({"vector_layers": [{"id": LAYER, "fields": {}}]}),
        }
        with open(os.path.join(base, "metadata.json"), "w") as f:
            json.dump(meta, f)
        with open(os.path.join(base, ".DS_Store"), "wb") as f:
            f.write(b"junk")
        r = run(os.path.join(SCRIPTS, "inventory.py"), self.src, self.inv)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def import_layer(self, compression):
        out = os.path.join(self.tmp, "%s-%s.mbtiles" % (LAYER, compression))
        r = run(
            os.path.join(SCRIPTS, "import_existing_tiles.py"),
            self.src,
            self.inv,
            LAYER,
            out,
            "--compression",
            compression,
            "--attribution",
            "test",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        final = os.path.join(self.tmp, compression, LAYER + ".mbtiles")
        os.makedirs(os.path.dirname(final), exist_ok=True)
        os.rename(out, final)
        return final

    def test_inventory(self):
        with open(os.path.join(self.inv, LAYER + ".json")) as f:
            summary = json.load(f)
        self.assertEqual(summary["tile_files"], len(TILES))
        self.assertEqual(summary["min_zoom"], 0)
        self.assertEqual(summary["max_zoom"], 12)
        self.assertEqual(
            sorted(o["path"] for o in summary["other_files"]), [".DS_Store", "metadata.json"]
        )
        self.assertEqual(summary["gzip_tiles"], 0)
        self.assertIn("SA2_CODE_2021", summary["schema_sample"]["properties"])
        with open(os.path.join(self.inv, LAYER + ".tiles.tsv")) as f:
            rows = [l.split("\t")[:3] for l in f]
        self.assertEqual([tuple(map(int, r)) for r in rows], sorted(TILES))

    def test_mbtiles_rows_use_tms_scheme(self):
        path = self.import_layer("gzip")
        db = sqlite3.connect(path)
        row = db.execute(
            "SELECT tile_row, tile_data FROM tiles WHERE zoom_level=12 AND tile_column=3766 AND tile_row=1636"
        ).fetchone()
        self.assertIsNotNone(row, "12/3766/2459 should be stored at TMS row 1636")
        self.assertTrue(mvt.is_gzip(row[1]))
        self.assertEqual(gzip.decompress(row[1]), self.tile)
        meta = dict(db.execute("SELECT name, value FROM metadata"))
        self.assertEqual(meta["name"], LAYER)
        self.assertEqual(meta["format"], "pbf")
        self.assertEqual(meta["attribution"], "test")
        db.close()

    def test_validate_accepts_both_encodings(self):
        for compression in ("gzip", "none"):
            path = self.import_layer(compression)
            r = validate_tiles.validate(self.inv, path)
            self.assertTrue(r["ok"], r["errors"])
            self.assertEqual(r["gzip_tiles"], len(TILES) if compression == "gzip" else 0)

    def test_validate_detects_changes(self):
        path = self.import_layer("gzip")
        db = sqlite3.connect(path)
        db.execute(
            "UPDATE tiles SET tile_data=? WHERE zoom_level=1",
            (gzip.compress(self.tile + b"\x20\x7f"),),
        )
        db.execute("DELETE FROM tiles WHERE zoom_level=0")
        db.execute(
            "INSERT INTO tiles VALUES (5, 1, 1, ?)", (gzip.compress(self.tile),)
        )
        db.commit()
        db.close()
        r = validate_tiles.validate(self.inv, path)
        self.assertFalse(r["ok"])
        text = "; ".join(r["errors"])
        self.assertIn("1 tiles missing", text)
        self.assertIn("1 tiles differ", text)
        self.assertIn("1 extra tiles", text)

    def test_import_refuses_changed_source(self):
        with open(os.path.join(self.src, LAYER, "0", "0", "0.pbf"), "ab") as f:
            f.write(b"changed")
        r = run(
            os.path.join(SCRIPTS, "import_existing_tiles.py"),
            self.src,
            self.inv,
            LAYER,
            os.path.join(self.tmp, "x.mbtiles"),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("differs from the inventory", r.stdout + r.stderr)

    def test_tile_id_hilbert_order(self):
        self.assertEqual(validate_tiles.tileid_to_zxy(0), (0, 0, 0))
        self.assertEqual(
            [validate_tiles.tileid_to_zxy(i) for i in range(1, 5)],
            [(1, 0, 0), (1, 0, 1), (1, 1, 1), (1, 1, 0)],
        )
        self.assertEqual(validate_tiles.tileid_to_zxy(5), (2, 0, 0))

    def build_archives(self, out, pmtiles_convert):
        """Run build_archives.sh with a stand-in for the pmtiles CLI."""
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir, exist_ok=True)
        cli = os.path.join(bin_dir, "pmtiles")
        with open(cli, "w") as f:
            f.write(
                "#!/bin/sh\n"
                'if [ "$1" = version ]; then echo "pmtiles 1.31.2, test"; exit; fi\n'
                + pmtiles_convert
                + "\n"
            )
        os.chmod(cli, 0o755)
        return subprocess.run(
            [os.path.join(SCRIPTS, "build_archives.sh"), self.src, out, LAYER],
            capture_output=True,
            text=True,
            check=False,
            env=dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"]),
        )

    def test_build_stops_when_a_background_job_fails(self):
        out = os.path.join(self.tmp, "out")
        old = [
            os.path.join(out, "pmtiles", LAYER + ".pmtiles"),
            os.path.join(out, "pmtiles", "SHA256SUMS"),
            os.path.join(out, "manifest.json"),
        ]
        os.makedirs(os.path.join(out, "pmtiles"))
        for path in old:
            with open(path, "w") as f:
                f.write("from an earlier build")

        r = self.build_archives(out, "echo disk full >&2; exit 1")

        self.assertNotEqual(r.returncode, 0)
        self.assertIn("failed: convert " + LAYER, r.stderr)
        self.assertIn("disk full", r.stderr)
        self.assertNotIn("== validate", r.stdout)
        for path in old:
            self.assertFalse(os.path.exists(path), path)

    def test_build_stops_when_packing_fails(self):
        out = os.path.join(self.tmp, "out")
        # a folder where the archive should go makes the pack step fail
        os.makedirs(os.path.join(out, "mbtiles", LAYER + ".mbtiles"))

        r = self.build_archives(out, "exit 0")

        self.assertNotEqual(r.returncode, 0)
        self.assertIn("failed: pack " + LAYER, r.stderr)
        self.assertNotIn("== convert", r.stdout)

    @unittest.skipIf(shutil.which("pmtiles") is None, "pmtiles CLI not on PATH")
    def test_pmtiles_conversion_and_manifest(self):
        mb = self.import_layer("gzip")
        pm_dir = os.path.join(self.tmp, "pm")
        os.makedirs(pm_dir)
        pm = os.path.join(pm_dir, LAYER + ".pmtiles")
        subprocess.run(["pmtiles", "convert", mb, pm], check=True, capture_output=True)
        r = validate_tiles.validate(self.inv, pm)
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["tile_compression"], "gzip")
        self.assertEqual(r["tile_contents"], 4)  # two identical tiles stored once
        tilesets = os.path.join(self.tmp, "tilesets.json")
        with open(tilesets, "w") as f:
            json.dump(
                {
                    "dataVersion": "0.0.0",
                    "tileFormat": "pmtiles",
                    "defaults": {"scheme": "xyz", "crs": "EPSG:3857", "generator": "test"},
                    "sources": {LAYER: {"attribution": "test"}},
                },
                f,
            )
        manifest = os.path.join(self.tmp, "manifest.json")
        out = run(os.path.join(SCRIPTS, "make_manifest.py"), tilesets, self.inv, pm_dir, manifest)
        self.assertEqual(out.returncode, 0, out.stderr)
        with open(manifest) as f:
            m = json.load(f)
        r = validate_tiles.validate(None, pm, manifest=m)
        self.assertTrue(r["ok"], r["errors"])
        # the same tiles in another archive: only accepted with content_only
        m["sources"][LAYER]["archive"]["sha256"] = "0" * 64
        r = validate_tiles.validate(None, pm, manifest=m)
        self.assertFalse(r["ok"])
        r = validate_tiles.validate(None, pm, manifest=m, content_only=True)
        self.assertTrue(r["ok"], r["errors"])
        m["sources"][LAYER]["original"]["tiles_tsv_sha256"] = "0" * 64
        r = validate_tiles.validate(None, pm, manifest=m, content_only=True)
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
