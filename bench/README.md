# Benchmark harness

Compares three ways of serving the existing region tiles, with the real tile set (1,123,298 tiles):

- **A** NGINX serving the static tree (`nginx-raw`: the original uncompressed `.pbf` files, like `tiles.magda.io`; `nginx-gz`: the same tiles pre-gzipped, `gzip_static always` + `gunzip on`)
- **B** Martin + MBTiles (`martin-mbtiles-flat-*`: flat schema; `martin-mbtiles-norm-*`: normalized schema, identical tiles stored once)
- **C** Martin + PMTiles (identical tiles stored once)

Martin variants differ by cache: `c0` (`cache.size_mb: 0`, which also turns off the PMTiles directory cache), `c32` (32 MB, Martin's default split) and `dir8` (no tile cache, 8 MB PMTiles directory cache: the configuration the chart uses). All archives hold gzipped tiles. The results and the decision are in [RESULTS.md](./RESULTS.md).

## Files

| File | Purpose |
| --- | --- |
| `make_static_tar.py` | Writes the inventoried static tree (raw or `--gzip`) as a tar for the NGINX images |
| `prototypes/nginx/`, `prototypes/martin/` | Dockerfiles and server configurations of the prototypes |
| `make_corpus.py` | Repeatable request corpora from the inventory (`browse`, `random`, `hot`, `largest`, `missing`) |
| `load.js` | k6 script: closed-loop clients over a corpus, or each path once (`ONCE=1`) |
| `k8s/` | The k6 pod and the server Deployment template (namespace `rt-bench`) |
| `run_bench.py` | Deploys each variant, runs the scenarios and records requests/s, latency, statuses, and the server container's CPU (cgroup `usage_usec`) and memory (anon, file, total, sampled every 0.5 s) |
| `node-image-cost.sh` | Pull/extract time, unpacked size, inodes and removal time of an image on a clean containerd node |
| `smoke.sh` | Quick HTTP behaviour probe of a server |
| `summarize.py` | Markdown tables from `run_bench.py` results |

## Running

On a minikube cluster with the docker runtime, with the archives built (`scripts/build_archives.sh`) and an inventory in `build/inventory`:

```bash
python3 bench/make_corpus.py build/inventory build/corpus
python3 bench/make_static_tar.py <static-root> build/inventory build/static/tiles-raw.tar
python3 bench/make_static_tar.py <static-root> build/inventory build/static/tiles-gz.tar --gzip

eval $(minikube docker-env)
docker run -d --name rt-bench-registry -p 127.0.0.1:5001:5000 registry:2
# build contexts: prototypes/nginx + tiles.tar; prototypes/martin + data/<archives>
docker build --build-arg ENCODING=raw -t localhost:5001/rt-nginx-raw:bench <nginx-raw-context>
docker build --build-arg FORMAT=pmtiles -t localhost:5001/rt-martin-pmtiles-gzip:bench <martin-pmtiles-context>
docker build --build-arg FORMAT=pmtilesdir -t localhost:5001/rt-martin-pmtiles-gzip:dir8 <martin-pmtiles-context>
# ... and the other variants (see run_bench.py VARIANTS); push them to the registry

kubectl create ns rt-bench
kubectl -n rt-bench create configmap rt-corpus --from-file=build/corpus/
kubectl -n rt-bench create configmap rt-load-script --from-file=bench/load.js
kubectl -n rt-bench apply -f bench/k8s/k6.yaml

python3 bench/run_bench.py build/reports/bench-direct.jsonl
python3 bench/summarize.py build/reports/bench-direct.jsonl
```

Through MAGDA's gateway: add the per-source routes to the gateway (`region-tiles/<ID>` to `http://rt-server.rt-bench.svc.cluster.local:3000/<ID>`), then

```bash
python3 bench/run_bench.py build/reports/bench-gateway.jsonl --quick \
  --base-url http://gateway.<magda-namespace>.svc.cluster.local --path-prefix /api/v0/region-tiles \
  --extra-pod <magda-namespace>/<gateway-pod> --variants martin-pmtiles-dir8,nginx-gz
```

Image cost on a clean node: run a `docker:dind` container (containerd image store) next to the registry and run `node-image-cost.sh <registry> <trials> <image:tag>...` inside it.

Cold runs drop the node's page cache (`/proc/sys/vm/drop_caches`): only do that on a test node.
