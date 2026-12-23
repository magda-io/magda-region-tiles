#!/usr/bin/env python3
"""Summarise run_bench.py results (JSON lines) as markdown tables.

Browse runs are repeated (trials): the table shows the median of the
trials' requests/s and latency percentiles, and the range of requests/s.

Usage: summarize.py <results.jsonl> [more.jsonl ...]
"""

import json
import statistics
import sys
from collections import OrderedDict, defaultdict

MIB = 2 ** 20


def load(paths):
    rows = []
    for p in paths:
        with open(p) as f:
            rows += [json.loads(l) for l in f if l.strip()]
    return rows


def fmt(v, digits=1):
    return ("%%.%df" % digits) % v


def main():
    rows = load(sys.argv[1:])
    variants = list(OrderedDict.fromkeys((r["variant"], r.get("via", "direct")) for r in rows))
    idle = {}
    runs = defaultdict(list)
    for r in rows:
        key = (r["variant"], r.get("via", "direct"))
        if r["case"] in ("idle-after-start", "idle-after-load"):
            idle[key + (r["case"],)] = r["mem"]
        elif "requests" in r:
            label = r["case"].split("-t")[0] if r["case"].startswith("browse-t") else r["case"]
            runs[key + (label, r["vus"])].append(r)

    print("### Browse (region panel sessions), %s trials, median\n" % max(
        (len(v) for k, v in runs.items() if k[2] == "browse"), default=0))
    print("| Variant | Via | Clients | Requests/s (range) | p50 ms | p95 ms | p99 ms | CPU ms / 1k req | Max anon MiB | Max cgroup MiB |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for v in variants:
        for vus in (1, 10, 50):
            rs = runs.get(v + ("browse", vus))
            if not rs:
                continue
            rps = [r["rps"] for r in rs]
            med = lambda k: statistics.median(r["lat_ms"][k] for r in rs)
            srv = [r["containers"]["server"] for r in rs]
            print(
                "| %s | %s | %d | %s (%s–%s) | %s | %s | %s | %s | %s | %s |"
                % (
                    v[0],
                    v[1],
                    vus,
                    fmt(statistics.median(rps), 0),
                    fmt(min(rps), 0),
                    fmt(max(rps), 0),
                    fmt(med("med"), 2),
                    fmt(med("p(95)"), 2),
                    fmt(med("p(99)"), 2),
                    fmt(statistics.median(s["cpu_ms_per_1k_req"] for s in srv)),
                    fmt(max(s["mem_during"].get("max_anon", 0) for s in srv) / MIB),
                    fmt(max(s["mem_during"].get("max_current", 0) for s in srv) / MIB),
                )
            )
    print()
    print("### Other scenarios, 10 clients\n")
    print("| Variant | Via | Scenario | Requests/s | p50 ms | p95 ms | p99 ms | CPU ms / 1k req | Max anon MiB | Statuses |")
    print("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |")
    for v in variants:
        for label in ("cold-once", "cold-random", "warm-random", "hot", "largest", "missing", "browse-identity"):
            for r in runs.get(v + (label, 10), []):
                s = r["containers"]["server"]
                st = ", ".join("%s: %d" % (k, n) for k, n in r["status"].items() if n)
                print(
                    "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |"
                    % (
                        v[0],
                        v[1],
                        label,
                        fmt(r["rps"], 0),
                        fmt(r["lat_ms"]["med"], 2),
                        fmt(r["lat_ms"]["p(95)"], 2),
                        fmt(r["lat_ms"]["p(99)"], 2),
                        fmt(s["cpu_ms_per_1k_req"]),
                        fmt(s["mem_during"].get("max_anon", 0) / MIB),
                        st,
                    )
                )
    if any("extra" in r.get("containers", {}) for r in rows):
        print()
        print("### Gateway container during the same runs\n")
        print("| Variant | Scenario | Clients | Gateway CPU ms / 1k req | Gateway throttled s | Gateway max anon MiB |")
        print("| --- | --- | ---: | ---: | ---: | ---: |")
        for r in rows:
            g = r.get("containers", {}).get("extra")
            if g:
                print(
                    "| %s | %s | %d | %s | %s | %s |"
                    % (
                        r["variant"],
                        r["case"],
                        r["vus"],
                        fmt(g["cpu_ms_per_1k_req"]),
                        fmt(g["throttled_s"]),
                        fmt(g["mem_during"].get("max_anon", 0) / MIB),
                    )
                )
    print()
    print("### Idle memory\n")
    print("| Variant | Via | After start: anon / file / cgroup MiB | After load: anon / file / cgroup MiB |")
    print("| --- | --- | --- | --- |")
    for v in variants:
        cells = []
        for c in ("idle-after-start", "idle-after-load"):
            m = idle.get(v + (c,))
            cells.append(
                "%s / %s / %s" % (fmt(m.get("anon", 0) / MIB), fmt(m.get("file", 0) / MIB), fmt(m["memory_current"] / MIB))
                if m
                else "–"
            )
        print("| %s | %s | %s | %s |" % (v[0], v[1], cells[0], cells[1]))


if __name__ == "__main__":
    main()
