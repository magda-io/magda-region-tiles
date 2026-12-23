# Benchmark results and decision

Run on 23 December 2026 with the original tile set (all eight layers). That set had the electoral layer `ELB_2021`, which was later replaced by `CED_2021`: about the same size (21 MB instead of 18 MB as PMTiles), so the results still apply. The harness and the steps to repeat it are in [README.md](./README.md).

**Decision: Martin 2.1.0 + PMTiles**, no tile cache, an 8 MB PMTiles directory cache, 2 workers, one replica; requests 25m CPU / 64Mi memory, memory limit 256Mi, no CPU limit.

- The archives cost a node 324 MB and 9 files. The same tiles as static files cost 4.8–4.9 GB and 1.13 million inodes, and take 70–110 s to pull and extract instead of 3 s.
- Behind MAGDA's gateway, all three servers perform the same: the gateway is the bottleneck.
- PMTiles is smaller than MBTiles and Martin uses about a seventh of the memory with it.

## Environment

| | |
| --- | --- |
| Host | Apple M5, macOS, Docker Desktop VM (5 CPUs, 14 GB), linux/arm64 |
| Cluster | minikube, Kubernetes 1.35.1, Docker 29.2.1 (overlay2), one node, shared with a running MAGDA deployment |
| Servers | Martin 2.1.0, NGINX 1.30.6 (`nginx-unprivileged`, alpine), one replica each, no CPU limit; memory limits 256Mi (Martin) and 128Mi (NGINX) |
| Load | k6 in a pod on the same node, closed loop without think time, 20 s per run, `Accept-Encoding: gzip` unless stated |
| CPU and memory | the server container's cgroup: `usage_usec`, and `anon` / total memory sampled every 0.5 s |

The load generator, the servers and MAGDA share five CPUs, so read the numbers as a comparison between the variants, not as capacity figures. Differences of less than about 20% are noise.

## The data

| | |
| --- | ---: |
| Tiles | 1,123,298 |
| Directories | 7,945 |
| Tile bytes (uncompressed MVT) | 849,216,501 |
| Allocated on the source disk | 4.82 GB |
| Mean / largest tile | 756 B / 3.3 MB (SA1, zoom 4) |
| Distinct tiles | 222,421 (20%; 8% of STE to 36% of SA1) |

No tile is gzipped or empty. The mean tile is far smaller than a disk block, and 80% of the tiles repeat another tile of their layer (mostly the inside of a large region), so both packing and deduplication pay off.

| Format (8 archives, all validated tile by tile against the source) | Size |
| --- | ---: |
| Static files, uncompressed / gzipped (allocated in an image layer) | 4.87 GB / 4.77 GB |
| MBTiles, flat, uncompressed tiles | 973 MB |
| MBTiles, flat, gzipped tiles | 725 MB |
| MBTiles, normalized, gzipped tiles | 376 MB |
| **PMTiles, gzipped tiles** | **324 MB** |

## Cost on a node

Each image pulled from a local registry on a clean containerd node (Docker-in-Docker), 3 trials.

| Image | Registry size | Pull + extract | Disk used on the node | Data layer | Inodes | Remove |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| NGINX, raw tiles | 287 MB | 76–77 s | 5.22 GB | 4.87 GB | 1,131,243 | 7–19 s |
| NGINX, gzipped tiles | 357 MB | 67–109 s | 5.19–5.37 GB | 4.77 GB | 1,131,243 | 6–8 s |
| Martin + MBTiles, flat | 364 MB | 3.6–4.6 s | 1.16 GB | 725 MB | 9 | 0.1 s |
| Martin + MBTiles, normalized | 339 MB | 2.6–3.0 s | 0.78 GB | 376 MB | 9 | 0.07 s |
| **Martin + PMTiles** | 325 MB | 2.7–3.3 s | 0.72 GB | 324 MB | 9 | 0.07 s |

"Disk used" includes the compressed blobs, which containerd keeps, and the base image. The registry is local: over a real network the transfer time comes on top, and is similar for all variants. A static image's registry size is small too; its cost is the unpacking and the inodes.

## Direct requests

`c0` / `c32`: Martin with `cache.size_mb` 0 / 32. `dir8`: no tile cache and an 8 MB PMTiles directory cache. With `cache.size_mb: 0` alone, Martin also turns the directory cache off and reads and decompresses the directory for every tile, which costs 4–6 times the CPU.

### Region panel sessions

A zoom from 4 to 12 on a random place in a random layer, 12 tiles at each zoom, ocean included. Median of 3 trials.

| Variant | Clients | Requests/s | p50 ms | p95 ms | p99 ms | CPU ms per 1,000 requests | Peak anon MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NGINX raw | 1 | 5,348 | 0.12 | 0.26 | 0.61 | 50 | 15 |
| | 10 | 11,324 | 0.47 | 2.41 | 6.00 | 59 | 15 |
| | 50 | 10,592 | 2.93 | 14.05 | 26.20 | 70 | 15 |
| NGINX gzipped | 1 | 6,879 | 0.11 | 0.19 | 0.41 | 40 | 15 |
| | 10 | 18,920 | 0.34 | 1.19 | 2.97 | 42 | 15 |
| | 50 | 17,296 | 1.89 | 7.78 | 16.30 | 48 | 15 |
| **PMTiles dir8 (chosen)** | 1 | 8,750 | 0.08 | 0.13 | 0.23 | 42 | 29 |
| | 10 | 21,224 | 0.28 | 1.18 | 2.62 | 55 | 30 |
| | 50 | 24,840 | 1.38 | 5.56 | 10.95 | 47 | 31 |
| PMTiles c32 | 1 | 7,977 | 0.08 | 0.17 | 0.30 | 43 | 58 |
| | 10 | 22,423 | 0.27 | 1.04 | 2.43 | 42 | 54 |
| | 50 | 23,831 | 1.49 | 5.54 | 11.95 | 39 | 56 |
| PMTiles c0 | 1 | 2,514 | 0.31 | 0.53 | 1.12 | 267 | 30 |
| | 10 | 8,549 | 0.89 | 2.60 | 5.15 | 261 | 29 |
| | 50 | 14,202 | 2.47 | 9.66 | 16.12 | 168 | 30 |
| MBTiles normalized c0 | 1 | 6,524 | 0.11 | 0.17 | 0.36 | 91 | 211 |
| | 10 | 14,978 | 0.40 | 1.84 | 3.39 | 122 | 213 |
| | 50 | 19,328 | 1.80 | 7.14 | 14.12 | 115 | 213 |
| MBTiles normalized c32 | 1 | 9,301 | 0.06 | 0.15 | 0.32 | 45 | 209 |
| | 10 | 21,793 | 0.25 | 1.22 | 2.71 | 58 | 209 |
| | 50 | 25,069 | 1.29 | 5.79 | 11.40 | 56 | 209 |
| MBTiles flat c0 | 1 | 6,804 | 0.11 | 0.16 | 0.33 | 83 | 203 |
| | 10 | 18,503 | 0.31 | 1.56 | 3.04 | 87 | 205 |
| | 50 | 22,023 | 1.40 | 6.79 | 14.01 | 77 | 207 |

The `c32` rows flatter the tile cache, because the 20,000 requested tiles largely fit in it. The chosen variant matches them without a tile cache.

### Cold, and other request mixes

Cold: 20,000 random tiles, each requested once, 10 clients, on a freshly started server with the page cache dropped.

| Variant | Requests/s | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| NGINX raw | 5,284 | 1.44 | 4.22 | 6.32 |
| NGINX gzipped | 5,395 | 0.98 | 4.91 | 7.15 |
| **PMTiles dir8** | 22,410 | 0.23 | 1.28 | 2.86 |
| PMTiles c32 | 28,161 | 0.22 | 0.86 | 2.04 |
| MBTiles normalized c0 | 18,610 | 0.33 | 1.45 | 2.84 |

The disk is a fast NVMe behind a VM, so a node with network-attached disks would show a bigger gap between one file per tile and a packed archive.

The chosen variant, 10 clients:

| Requests | Requests/s | p95 ms | CPU ms per 1,000 requests |
| --- | ---: | ---: | ---: |
| Random tiles (warm) | 34,010 | 0.63 | 32 |
| Zoom 0–6, all layers | 21,434 | 1.19 | 60 |
| The 20 largest tiles of each layer | 17,909 | 1.36 | 85 |
| Ocean (no tile, `204`) | 34,530 | 0.62 | 24 |
| Panel sessions, client without gzip | 18,057 | 1.47 | 100 |

No run of any variant had a failed request.

### Memory

| Variant | Idle anon | Peak anon | Notes |
| --- | ---: | ---: | --- |
| NGINX | 4 MiB | 15 MiB | the container sat at its 128Mi limit in every run, about 90 MiB of it kernel dentries and inodes of the files it had opened |
| **PMTiles dir8** | 19 MiB | 48 MiB (client without gzip), 31 MiB otherwise | total with page cache at most 120 MiB |
| PMTiles c32 | 19 MiB | 78 MiB (without gzip), 58 MiB otherwise | |
| MBTiles, all | 18 MiB | 203–239 MiB | SQLite connections and page caches; close to the 256Mi limit |

So a 64Mi request and a 256Mi limit leave PMTiles plenty of room. MBTiles would need a higher limit.

## Through MAGDA's gateway

The gateway of a MAGDA 7.0.0-alpha.3 deployment (default 200m CPU limit), one route per source, 10 clients, one trial.

| Variant | Mix | Requests/s | p50 ms | p95 ms | Server CPU ms / 1,000 | Gateway CPU ms / 1,000 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| **PMTiles dir8** | panel sessions | 312 | 4.9 | 94 | 120 | 630 |
| | cold, each tile once | 289 | 5.4 | 97 | 121 | 682 |
| | largest tiles | 247 | 6.7 | 98 | 175 | 800 |
| NGINX gzipped | panel sessions | 306 | 30.1 | 91 | 108 | 645 |
| | cold, each tile once | 303 | 5.6 | 94 | 156 | 648 |
| | largest tiles | 257 | 6.5 | 96 | 104 | 768 |
| MBTiles normalized c0 | panel sessions | 326 | 5.0 | 92 | 205 | 600 |
| | cold, each tile once | 334 | 4.9 | 93 | 198 | 586 |
| | largest tiles | 270 | 6.5 | 96 | 314 | 731 |

- The gateway spends 0.5–0.8 ms of CPU per request, 4–6 times what Martin does, and its CPU limit throttles it: that sets the requests/s and the ~90 ms p95 (one 100 ms CFS period) for every backend. Tile capacity behind the gateway scales with the gateway's CPU limit and replicas, not the tile server's.
- A region panel view needs about 12 tiles, so ~300 requests/s is about 25 views per second on a gateway with 0.2 CPU.
- Gzipped tiles pass through unchanged (not compressed twice), and `Cache-Control`, `ETag` and `304` work.

An earlier run of this scenario was thrown away: the host went to sleep during it.

## Why this decision

| | Static files + NGINX | Martin + MBTiles | Martin + PMTiles |
| --- | --- | --- | --- |
| Node disk and inodes | 4.8–4.9 GB, 1.13 M inodes | 376–725 MB, 9 files | **324 MB, 9 files** |
| Pull + extract | 67–109 s | 2.6–4.6 s | **2.7–3.3 s** |
| Latency behind the gateway | same | same | same |
| CPU per tile | ~0.05 ms | ~0.1 ms (0.05 with a cache) | ~0.05 ms |
| Memory | 15 MiB + ~90 MiB kernel | ~210 MiB | **~30 MiB** |
| Tile URL | keeps `.pbf` | no suffix | no suffix |

NGINX uses the least application memory and keeps the old URL shape, but MAGDA's client doesn't need the `.pbf` suffix, and nothing in the request path makes up for a million files on every node. Between the archives, PMTiles is smaller, needs far less memory in Martin and is made for read-only data.

## Limits of this benchmark

- One machine, arm64, one node, with the load generator on the same CPUs. amd64 images are built but weren't benchmarked.
- The gateway was an alpha.3 build with its default resources, and the gateway runs were single trials.
- Rolling-update overlap (old and new image on one node) wasn't measured; it's twice the "disk used" figure at worst, less when the data layer is unchanged.
