#!/usr/bin/env python3
"""Run the tile server benchmark on a minikube (docker runtime) cluster.

For each server variant it deploys one pod in namespace rt-bench, then runs
k6 scenarios from the rt-k6 pod and records, per run: requests/s, latency
percentiles, status counts, CPU used by the server container (cgroup
usage_usec, so CPU per 1,000 requests) and its memory (current, anon and
file/page cache sampled every 0.5 s during the run).

Cold runs drop the node's page cache right after a fresh pod start; warm
runs follow on the same pod.

Usage: run_bench.py <out.jsonl> [--variants a,b] [--duration 20s]
       [--trials 3] [--base-url URL --suffix S --cg-extra POD]
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
NS = "rt-bench"

NGINX = dict(cpu_request="10m", mem_request="16Mi", mem_limit="128Mi", suffix=".pbf")
MARTIN = dict(cpu_request="25m", mem_request="64Mi", mem_limit="256Mi", suffix="")
VARIANTS = {
    "nginx-raw": dict(NGINX, image="localhost:5001/rt-nginx-raw:bench", cache_mb=0),
    "nginx-gz": dict(NGINX, image="localhost:5001/rt-nginx-gz:bench", cache_mb=0),
    "martin-pmtiles-c0": dict(
        MARTIN, image="localhost:5001/rt-martin-pmtiles-gzip:bench", cache_mb=0
    ),
    "martin-pmtiles-c32": dict(
        MARTIN, image="localhost:5001/rt-martin-pmtiles-gzip:bench", cache_mb=32
    ),
    "martin-pmtiles-dir8": dict(
        MARTIN, image="localhost:5001/rt-martin-pmtiles-gzip:dir8", cache_mb=0
    ),
    "martin-mbtiles-norm-c0": dict(
        MARTIN, image="localhost:5001/rt-martin-mbtiles-gzip-norm:bench", cache_mb=0
    ),
    "martin-mbtiles-norm-c32": dict(
        MARTIN, image="localhost:5001/rt-martin-mbtiles-gzip-norm:bench", cache_mb=32
    ),
    "martin-mbtiles-flat-c0": dict(
        MARTIN, image="localhost:5001/rt-martin-mbtiles-gzip:bench", cache_mb=0
    ),
}


def sh(cmd, check=True, input=None):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, input=input)
    if check and r.returncode != 0:
        raise RuntimeError("%s failed: %s" % (cmd, r.stderr[-2000:]))
    return r.stdout


def node(cmd, check=True):
    return sh(["minikube", "ssh", "--", cmd], check=check)


def kubectl(*args, **kw):
    return sh(["kubectl", "-n", NS] + list(args), **kw)


def cgroup_of(pod, ns=NS, container_index=0):
    st = json.loads(sh(["kubectl", "-n", ns, "get", "pod", pod, "-o", "json"]))
    cid = st["status"]["containerStatuses"][container_index]["containerID"].split("//")[1]
    path = node(
        "find /sys/fs/cgroup/kubepods -maxdepth 3 -type d -name '%s'" % cid
    ).strip()
    if not path:
        raise RuntimeError("no cgroup for %s" % pod)
    return path


def read_cg(path):
    out = node(
        "cat %s/cpu.stat %s/memory.current; grep -E '^(anon|file) ' %s/memory.stat"
        % (path, path, path)
    )
    vals = {}
    lines = out.split("\n")
    for line in lines:
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("usage_usec", "anon", "file", "throttled_usec"):
            vals[parts[0]] = int(parts[1])
        elif len(parts) == 1 and parts[0].isdigit():
            vals["memory_current"] = int(parts[0])
    return vals


class Sampler(threading.Thread):
    """Sample memory.current/anon/file every 0.5 s on the node."""

    def __init__(self, paths):
        super().__init__(daemon=True)
        self.paths = paths
        self.proc = None
        self.samples = {p: [] for p in paths}

    def run(self):
        loop = "; ".join(
            "echo %s $(cat %s/memory.current) $(grep -E '^(anon|file) ' %s/memory.stat | tr '\\n' ' ')"
            % (i, p, p)
            for i, p in enumerate(self.paths)
        )
        self.proc = subprocess.Popen(
            ["minikube", "ssh", "--", "while true; do %s; sleep 0.5; done" % loop],
            stdout=subprocess.PIPE,
            text=True,
        )
        for line in self.proc.stdout:
            parts = line.split()
            try:
                idx = int(parts[0])
                cur = int(parts[1])
                kv = dict(zip(parts[2::2], (int(v) for v in parts[3::2])))
            except (ValueError, IndexError):
                continue
            self.samples[self.paths[idx]].append((cur, kv.get("anon", 0), kv.get("file", 0)))

    def stop(self):
        if self.proc:
            self.proc.terminate()
        self.join(timeout=5)
        out = {}
        for p, s in self.samples.items():
            if s:
                out[p] = {
                    "max_current": max(x[0] for x in s),
                    "max_anon": max(x[1] for x in s),
                    "max_file": max(x[2] for x in s),
                    "samples": len(s),
                }
        return out


def run_k6(base, suffix, corpus, vus, duration, encoding, once=False):
    out = kubectl(
        "exec",
        "rt-k6",
        "--",
        "k6",
        "run",
        "--quiet",
        "--no-color",
        "-e", "BASE=" + base,
        "-e", "SUFFIX=" + suffix,
        "-e", "CORPUS=/corpus/%s.txt" % corpus,
        "-e", "VUS=%d" % vus,
        "-e", "DURATION=" + duration,
        "-e", "ENCODING=" + encoding,
        "-e", "ONCE=" + ("1" if once else "0"),
        "/script/load.js",
    )
    data = json.loads(out[out.index("{") :])
    m = data["metrics"]

    def val(name, key="count"):
        return m.get(name, {}).get("values", {}).get(key, 0)

    d = m["http_req_duration"]["values"]
    return {
        "requests": val("http_reqs"),
        "rps": round(val("http_reqs", "rate"), 1),
        "lat_ms": {k: round(v, 2) for k, v in d.items()},
        "ttfb_p95_ms": round(m["http_req_waiting"]["values"]["p(95)"], 2),
        "bytes_received": val("data_received"),
        "status": {
            s: val("status_%s" % s) for s in ("200", "204", "304", "404", "other")
        },
        "failed_checks": m["checks"]["values"].get("fails", 0),
    }


def deploy(name, v):
    kubectl("delete", "deployment", "rt-server", "--ignore-not-found", "--wait=true")
    sh(
        "kubectl -n %s wait --for=delete pod -l app=rt-server --timeout=120s" % NS,
        check=False,
    )
    with open(os.path.join(HERE, "k8s", "server.yaml.tpl")) as f:
        tpl = f.read()
    manifest = tpl
    for key, value in dict(
        variant=name,
        image=v["image"],
        cache_mb=v["cache_mb"],
        ready_path="/health",
        cpu_request=v["cpu_request"],
        mem_request=v["mem_request"],
        mem_limit=v["mem_limit"],
        read_only_root="true",
    ).items():
        manifest = manifest.replace("{%s}" % key, str(value))
    t0 = time.time()
    kubectl("apply", "-f", "-", input=manifest)
    kubectl("rollout", "status", "deployment/rt-server", "--timeout=300s")
    ready_s = time.time() - t0
    pod = kubectl(
        "get", "pod", "-l", "app=rt-server", "-o", "jsonpath={.items[0].metadata.name}"
    ).strip()
    return pod, round(ready_s, 1)


def run_case(rec, out, base, suffix, cg_paths, corpus, vus, duration, encoding, label, once=False):
    before = {p: read_cg(p) for p in cg_paths.values()}
    sampler = Sampler(list(cg_paths.values()))
    sampler.start()
    time.sleep(1)
    res = run_k6(base, suffix, corpus, vus, duration, encoding, once)
    mem = sampler.stop()
    after = {p: read_cg(p) for p in cg_paths.values()}
    res["containers"] = {}
    for role, p in cg_paths.items():
        cpu_s = (after[p]["usage_usec"] - before[p]["usage_usec"]) / 1e6
        res["containers"][role] = {
            "cpu_s": round(cpu_s, 3),
            "cpu_ms_per_1k_req": round(1e6 * cpu_s / max(res["requests"], 1), 1),
            "throttled_s": round(
                (after[p].get("throttled_usec", 0) - before[p].get("throttled_usec", 0)) / 1e6, 3
            ),
            "mem_after": after[p],
            "mem_during": mem.get(p, {}),
        }
    row = dict(rec, case=label, corpus=corpus, vus=vus, duration=duration, encoding=encoding, **res)
    out.write(json.dumps(row) + "\n")
    out.flush()
    srv = res["containers"].get("server", {})
    print(
        "%-24s %-22s vus=%-3d %8.1f rps p50=%6.2f p95=%7.2f p99=%7.2f cpu/1k=%7.1fms anon=%5.1fMiB cur=%6.1fMiB st=%s"
        % (
            rec["variant"],
            label,
            vus,
            res["rps"],
            res["lat_ms"]["med"],
            res["lat_ms"]["p(95)"],
            res["lat_ms"]["p(99)"],
            srv.get("cpu_ms_per_1k_req", 0),
            srv.get("mem_during", {}).get("max_anon", 0) / 2**20,
            srv.get("mem_during", {}).get("max_current", 0) / 2**20,
            res["status"],
        ),
        file=sys.stderr,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--duration", default="20s")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--base-url", help="benchmark through this URL (e.g. gateway)")
    ap.add_argument("--path-prefix", default="", help="added after --base-url")
    ap.add_argument("--extra-pod", help="ns/pod whose container CPU/memory is also recorded")
    ap.add_argument("--quick", action="store_true", help="browse at 10 VUs only")
    ap.add_argument("--cold-only", action="store_true", help="only the cold pass after a fresh start")
    args = ap.parse_args()

    with open(args.out, "a") as out:
        for name in args.variants.split(","):
            v = VARIANTS[name]
            pod, ready_s = deploy(name, v)
            cg = {"server": cgroup_of(pod)}
            if args.extra_pod:
                ens, epod = args.extra_pod.split("/")
                cg["extra"] = cgroup_of(epod, ns=ens)
            base = (args.base_url + args.path_prefix) if args.base_url else "http://rt-server:3000"
            rec = {
                "variant": name,
                "image": v["image"],
                "martin_cache_mb": v["cache_mb"],
                "via": "gateway" if args.base_url else "direct",
                "ready_s": ready_s,
                "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            time.sleep(10)
            idle = read_cg(cg["server"])
            out.write(json.dumps(dict(rec, case="idle-after-start", mem=idle)) + "\n")
            print("%-24s idle after start: anon=%.1fMiB current=%.1fMiB ready=%.1fs" % (
                name, idle.get("anon", 0) / 2**20, idle["memory_current"] / 2**20, ready_s), file=sys.stderr)
            sfx = v["suffix"]
            node("sync; echo 3 | sudo tee /proc/sys/vm/drop_caches >/dev/null")
            # every tile once, on a dropped page cache: a truly cold pass
            run_case(rec, out, base, sfx, cg, "random", 10, args.duration, "gzip", "cold-once", once=True)
            if args.cold_only:
                continue
            run_case(rec, out, base, sfx, cg, "random", 10, args.duration, "gzip", "cold-random")
            run_case(rec, out, base, sfx, cg, "random", 10, args.duration, "gzip", "warm-random")
            vus_list = (10,) if args.quick else (1, 10, 50)
            trials = 1 if args.quick else args.trials
            for t in range(trials):
                for vus in vus_list:
                    run_case(rec, out, base, sfx, cg, "browse", vus, args.duration, "gzip", "browse-t%d" % (t + 1))
            run_case(rec, out, base, sfx, cg, "hot", 10, args.duration, "gzip", "hot")
            run_case(rec, out, base, sfx, cg, "largest", 10, args.duration, "gzip", "largest")
            run_case(rec, out, base, sfx, cg, "missing", 10, args.duration, "gzip", "missing")
            run_case(rec, out, base, sfx, cg, "browse", 10, args.duration, "identity", "browse-identity")
            time.sleep(5)
            idle = read_cg(cg["server"])
            out.write(json.dumps(dict(rec, case="idle-after-load", mem=idle)) + "\n")


if __name__ == "__main__":
    main()
