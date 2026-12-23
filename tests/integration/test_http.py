#!/usr/bin/env python3
"""HTTP contract tests for a running magda-region-tiles server.

Usage: BASE_URL=http://127.0.0.1:3000 python3 tests/integration/test_http.py
       (set PATH_PREFIX, e.g. /api/v0/region-tiles, to test through a gateway;
       set SOURCES_ONLY=1 when only the source prefixes are routed)
"""

import gzip
import hashlib
import http.client
import json
import os
import sys
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "..", "fixtures")
sys.path.insert(0, os.path.join(HERE, "..", "..", "scripts"))
import mvt  # noqa: E402

BASE_URL = os.environ.get("BASE_URL", "http://127.0.0.1:3000")
PREFIX = os.environ.get("PATH_PREFIX", "")
SOURCES_ONLY = os.environ.get("SOURCES_ONLY") == "1"
SOURCES = [
    "STE_2021",
    "SA1_2021",
    "SA2_2021",
    "SA3_2021",
    "SA4_2021",
    "LGA_2023",
    "ELB_2021",
    "POA_2021",
]
SAMPLE = "/SA2_2021/12/3766/2459"
MVT_TYPES = ("application/x-protobuf", "application/vnd.mapbox-vector-tile")


def request(method, path, headers=None):
    u = urllib.parse.urlsplit(BASE_URL)
    conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(u.hostname, u.port, timeout=30)
    conn.request(method, PREFIX + path, headers=headers or {})
    res = conn.getresponse()
    body = res.read()
    hdrs = {k.lower(): v for k, v in res.getheaders()}
    conn.close()
    return res.status, hdrs, body


def assert_rejected(test, status, label):
    """A request that must not be served, and must not cause a server error.

    Through the MAGDA gateway an unrouted path is answered by the gateway
    itself (a redirect to its error page), so a 3xx counts there too.
    """
    low = 300 if SOURCES_ONLY else 400
    test.assertGreaterEqual(status, low, label)
    test.assertLess(status, 500, label)


def decoded(hdrs, body):
    return gzip.decompress(body) if hdrs.get("content-encoding") == "gzip" else body


class TileContract(unittest.TestCase):
    def test_sample_tile_matches_original(self):
        with open(os.path.join(FIXTURES, "SA2_2021-12-3766-2459.pbf"), "rb") as f:
            original = f.read()
        for enc in ("gzip", "identity"):
            status, hdrs, body = request("GET", SAMPLE, {"Accept-Encoding": enc})
            self.assertEqual(status, 200)
            self.assertIn(hdrs.get("content-type", "").split(";")[0], MVT_TYPES)
            self.assertEqual(decoded(hdrs, body), original, enc)
            if enc == "identity":
                self.assertNotIn("content-encoding", hdrs)
            else:
                self.assertEqual(hdrs.get("content-encoding"), "gzip")
                self.assertTrue(body[:2] == b"\x1f\x8b")
                # not compressed twice
                self.assertFalse(gzip.decompress(body)[:2] == b"\x1f\x8b")

    def test_sample_tiles_of_every_source(self):
        with open(os.path.join(FIXTURES, "sample-tiles.json")) as f:
            samples = json.load(f)["tiles"]
        self.assertEqual(sorted({s["source"] for s in samples}), sorted(SOURCES))
        for s in samples:
            path = "/%s/%d/%d/%d" % (s["source"], s["z"], s["x"], s["y"])
            status, hdrs, body = request("GET", path, {"Accept-Encoding": "gzip"})
            self.assertEqual(status, 200, path)
            raw = decoded(hdrs, body)
            self.assertEqual(hashlib.sha256(raw).hexdigest(), s["sha256"], path)
            layers = mvt.decode(raw)
            self.assertEqual([l["name"] for l in layers], [s["source"]], path)

    def test_cache_headers_and_conditional_request(self):
        status, hdrs, _ = request("GET", SAMPLE, {"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertIn("max-age=", hdrs.get("cache-control", ""))
        self.assertIn("accept-encoding", hdrs.get("vary", "").lower())
        etag = hdrs.get("etag")
        self.assertTrue(etag)
        status, _, body = request(
            "GET", SAMPLE, {"Accept-Encoding": "gzip", "If-None-Match": etag}
        )
        self.assertEqual(status, 304)
        self.assertEqual(body, b"")

    def test_head(self):
        status, hdrs, body = request("HEAD", SAMPLE)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(int(hdrs["content-length"]), 32090)

    def test_missing_tile_in_valid_layer(self):
        # a z12 ocean tile inside the layer's grid
        status, _, body = request("GET", "/SA2_2021/12/0/0")
        self.assertIn(status, (204, 404))
        self.assertEqual(body if status == 204 else b"", b"")

    def test_invalid_requests_are_rejected_without_server_errors(self):
        for path in (
            "/SA2_2021/13/0/0",  # above max zoom
            "/SA2_2021/12/99999/1",  # outside the grid
            "/SA2_2021/abc/1/1",
            "/NOPE_2021/1/1/1",
            "/SA2_2021/1/1",
        ):
            status, _, _ = request("GET", path)
            assert_rejected(self, status, path)

    def test_no_write_methods(self):
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            status, _, _ = request(method, SAMPLE)
            assert_rejected(self, status, method)
        status, _, _ = request("DELETE", "/cache/SA2_2021")
        assert_rejected(self, status, "DELETE /cache/SA2_2021")

    @unittest.skipIf(SOURCES_ONLY, "only source prefixes are routed")
    def test_operational_endpoints(self):
        status, _, body = request("GET", "/health")
        self.assertEqual(status, 200)
        for path in ("/config", "/reload", "/refresh", "/_/config"):
            status, _, _ = request("GET", path)
            self.assertEqual(status, 404, path)
        status, _, body = request("GET", "/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(sorted(json.loads(body)["tiles"]), sorted(SOURCES))

    def test_tilejson(self):
        status, _, body = request("GET", "/SA2_2021")
        if SOURCES_ONLY:
            # its tile URLs would show the cluster-internal service
            assert_rejected(self, status, "TileJSON")
            self.assertNotIn(b"region-tiles:3000", body)
        else:
            self.assertEqual(status, 200)
            doc = json.loads(body)
            self.assertEqual((doc["minzoom"], doc["maxzoom"]), (0, 12))
            # the target of a gateway route ends with a slash and relies on this
            self.assertEqual(request("GET", "/SA2_2021/")[0], 404)

    @unittest.skipIf(not SOURCES_ONLY, "only meaningful through the gateway")
    def test_operational_endpoints_not_routed(self):
        for path in ("/health", "/catalog", "/_/metrics", "/", "/config"):
            status, _, _ = request("GET", path)
            assert_rejected(self, status, path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
