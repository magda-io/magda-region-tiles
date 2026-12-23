# magda-region-tiles

![CI Workflow](https://github.com/magda-io/magda-region-tiles/actions/workflows/main.yml/badge.svg?branch=main) [![Release](https://img.shields.io/github/release/magda-io/magda-region-tiles.svg)](https://github.com/magda-io/magda-region-tiles/releases)

A small, read-only vector tile service for [MAGDA](https://github.com/magda-io/magda)'s region search filter. It runs [Martin](https://maplibre.org/martin/) with the eight Australian region boundary layers bundled in the image as [PMTiles](https://docs.protomaps.com/pmtiles/) archives, so a MAGDA deployment no longer needs the shared `https://tiles.magda.io` bucket.

- No database, cloud credentials, persistent volume, tile generation or internet access at runtime.
- Non-root, read-only root filesystem, no service account token. `linux/amd64` and `linux/arm64` images.
- Seven of the layers are the original tiles of `tiles.magda.io`, repacked without re-tiling: every tile is byte-for-byte identical once the gzip transfer encoding is removed. The electoral divisions (`CED_2021`) are new: they come from the ABS, where `tiles.magda.io` has an AEC-sourced `ELB_2021`.
- The code is Apache 2.0. The bundled boundaries are ABS data under CC BY 4.0: see [DATA_LICENSES.md](./DATA_LICENSES.md) for the credit to give when you share or display them.

The design and the benchmark behind the choice of Martin + PMTiles are in MAGDA's [region tiles design](https://github.com/magda-io/magda/blob/next/docs/design/region-tiles-design.md) and in [bench/RESULTS.md](./bench/RESULTS.md).

## Bundled region layers

| Source ID / MVT layer | Region | Region ID property | Name property | Publisher |
| --- | --- | --- | --- | --- |
| `STE_2021` | States and Territories 2021 | `STATE_CODE_2021` | `STATE_NAME_2021` | ABS |
| `SA1_2021` | Statistical Area Level 1 2021 | `SA1_CODE_2021` | `SA1_CODE_2021` | ABS |
| `SA2_2021` | Statistical Area Level 2 2021 | `SA2_CODE_2021` | `SA2_NAME_2021` | ABS |
| `SA3_2021` | Statistical Area Level 3 2021 | `SA3_CODE_2021` | `SA3_NAME_2021` | ABS |
| `SA4_2021` | Statistical Area Level 4 2021 | `SA4_CODE_2021` | `SA4_NAME_2021` | ABS |
| `LGA_2023` | Local Government Areas 2023 | `LGA_CODE_2023` | `LGA_NAME_2023` | ABS |
| `CED_2021` | Commonwealth Electoral Divisions 2021 | `CED_NAME_2021` | `CED_NAME_2021` | ABS |
| `POA_2021` | Postal Areas 2021 | `POA_CODE_2021` | `POA_CODE_2021` | ABS |

All layers use XYZ (Web Mercator) tile coordinates with zoom levels 0–12. Counts, checksums, property types and archive details are in [data/manifest.json](./data/manifest.json); licences and attribution in [DATA_LICENSES.md](./DATA_LICENSES.md).

## HTTP interface

| Request | Response |
| --- | --- |
| `GET /{sourceID}/{z}/{x}/{y}` | The MVT tile (`application/x-protobuf`). Gzipped (`Content-Encoding: gzip`) when the client accepts gzip, otherwise uncompressed. `Cache-Control: public, max-age=86400`, `ETag`, `Vary: Accept-Encoding`; `If-None-Match` gives `304`. `HEAD` is supported. |
| A tile inside a layer's grid that holds no boundaries (e.g. ocean) | `204 No Content`. MAGDA's map client draws nothing for it. |
| Zoom above 12, coordinates outside the grid, unknown source | `404` |
| `POST`, `PUT`, `DELETE`, ... | `405` |
| `GET /{sourceID}` | TileJSON of the source. Its tile URLs are built from the request's `Host` / `X-Forwarded-*` headers: keep it cluster-internal unless your proxy sets them |
| `GET /health`, `/catalog`, `/_/metrics` | Health check, source list, Prometheus metrics: keep them cluster-internal |

Tile URLs have no `.pbf` suffix (`/SA2_2021/12/3766/2459`); MAGDA's client doesn't depend on it.

**Expose only the source prefixes.** Martin's operational endpoints listen on the same port, so route only `/{sourceID}/...` paths to the service from outside the cluster. MAGDA's gateway does this with one route per source (see below). End each route's target with a slash (`.../SA2_2021/`): a request for just the source then gets `404` instead of the TileJSON, which would show the cluster-internal service URL.

## Using with MAGDA

### MAGDA v8 and later

`magda-core` includes this chart as a dependency, enabled by default (`global.regionTiles.enabled`), and its gateway serves the tiles at `/api/v0/region-tiles/{sourceID}/{z}/{x}/{y}` on the deployment's own origin. Nothing else is needed. See MAGDA's migration notes to opt out or to use an external tile server.

### Older MAGDA releases (standalone install)

Releases that support `search-api.appConfig.regionMapping` and `gateway.additionalRoutes` can use this service without upgrading MAGDA:

1. Install the chart in the MAGDA namespace:

   ```bash
   helm upgrade --install region-tiles oci://ghcr.io/magda-io/charts/magda-region-tiles \
     --version <version> -n <magda-namespace>
   ```

2. Add one gateway route per source to your MAGDA values. Only the source prefixes are exposed:

   ```yaml
   gateway:
     additionalRoutes:
       region-tiles/STE_2021: { to: http://region-tiles:3000/STE_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/SA1_2021: { to: http://region-tiles:3000/SA1_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/SA2_2021: { to: http://region-tiles:3000/SA2_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/SA3_2021: { to: http://region-tiles:3000/SA3_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/SA4_2021: { to: http://region-tiles:3000/SA4_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/LGA_2023: { to: http://region-tiles:3000/LGA_2023/, methods: [get], auth: false, statusCheck: false }
       region-tiles/CED_2021: { to: http://region-tiles:3000/CED_2021/, methods: [get], auth: false, statusCheck: false }
       region-tiles/POA_2021: { to: http://region-tiles:3000/POA_2021/, methods: [get], auth: false, statusCheck: false }
   ```

   If your deployment sets a complete `gateway.routes` list instead, add these entries to that list.

3. Point the region mapping at the new URLs. The search API returns a configured `regionMapping` instead of its built-in one (it doesn't merge them), so supply the **complete** mapping that matches your release, with the `server` templates changed. The electoral layer also needs the new layer and property names. For example, from the release's `magda-search-api/src/main/resources/regionMapping.json`:

   ```bash
   jq --arg base '/api/v0/region-tiles' '
     .regionWmsMap |= with_entries(.value.server = ($base + "/" + .value.layerName + "/{z}/{x}/{y}"))
     | .regionWmsMap.ELB |= (.layerName = "CED_2021" | .server = ($base + "/CED_2021/{z}/{x}/{y}")
         | .regionProp = "CED_NAME_2021" | .nameProp = "CED_NAME_2021")
     | {"search-api": {"appConfig": {"regionMapping": .}}}
   ' regionMapping.json > region-tiles-values.json
   ```

   Use `region-tiles-values.json` as an extra values file. A deployment served under a sub-path uses that path as the prefix (`/my-path/api/v0/region-tiles`); clients older than MAGDA v8 that load the mapping from a different origin need an absolute URL. A mapping that still uses the pre-v4.1 `FID_*` layers needs those legacy tiles, which this service doesn't bundle.

   The region filter keeps using your release's region index. Its electoral divisions have the same names, so selecting them works, but it holds the AEC boundaries: near an edge, the results can differ slightly from the map.

   Web clients older than v8 don't show the credit for the boundaries on the map, so give it elsewhere on your site, e.g. in the footer (see [DATA_LICENSES.md](./DATA_LICENSES.md)).

4. Check the region filter (all region types, selection, highlighting, results), then remove `https://tiles.magda.io` from `connectSrc` of the gateway's CSP.

To roll back, pin the previous image/chart version, or restore the previous mapping while the public bucket still exists.

### Custom archives

Mount your own `.pmtiles` or `.mbtiles` archives read-only and list them in `sources` (each source ID is also the MVT layer name the region mapping refers to). The `-slim` image tag has no bundled data. For example:

```yaml
image:
  tag: <version>-slim
sources:
  STE_2021: null # remove the bundled sources you don't serve
  # ...
  MY_REGIONS: /custom/my-regions.pmtiles
extraVolumes:
  - name: custom
    persistentVolumeClaim: { claimName: my-region-tiles, readOnly: true }
extraVolumeMounts:
  - { name: custom, mountPath: /custom, readOnly: true }
readinessProbe:
  httpGet: { path: /MY_REGIONS/0/0/0, port: http }
```

Martin refuses to start when a listed archive is missing or unreadable, so a bad mount shows up as a failed rollout. Spatial search on custom regions also needs matching region index sources (`indexer.appConfig.regionSources`) in MAGDA.

## Resources

Measured with the bundled tiles (details in [bench/RESULTS.md](./bench/RESULTS.md)): about 20 MiB of memory when idle and 30–50 MiB under load, and 0.05–0.1 ms of CPU per tile. Behind MAGDA's gateway there's no difference from serving the same tiles as static files with NGINX. The data adds 327 MB in a few files to a node, where the same tiles as static files take 4.9 GB and 1.13 million inodes. The kernel page cache of the archives counts towards the pod's memory but can be reclaimed.

## Requirements

Kubernetes: `>= 1.21.0`

| Repository | Name | Version |
|------------|------|---------|
| oci://ghcr.io/magda-io/charts | magda-common | 4.2.1 |

## Values

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| affinity | object | `{}` |  |
| cache.pmtilesDirectorySizeMb | int | 8 | Size of the PMTiles directory cache, in MB. Empty: Martin's default share of `sizeMb` (a quarter). |
| cache.sizeMb | int | `0` | Martin's total in-memory cache, in MB. 0 disables the tile cache and the PMTiles directory cache (unless `pmtilesDirectorySizeMb` is set). The archives are small and memory-mapped by the kernel page cache, so the application cache only saves CPU on repeated tiles. |
| cacheControl | string | `"public, max-age=86400"` | `Cache-Control` header of tile responses. Tile URLs aren't versioned, so keep the max age bounded to let new tiles reach browsers after an upgrade. |
| defaultImage.imagePullSecret | bool | `false` |  |
| defaultImage.pullPolicy | string | `"IfNotPresent"` |  |
| defaultImage.repository | string | `"ghcr.io/magda-io"` |  |
| deploymentAnnotations | object | `{}` |  |
| extraEnvs | list | `[]` | Extra environment variables of the Martin container. |
| extraVolumeMounts | list | `[]` | Extra volume mounts of the Martin container. |
| extraVolumes | list | `[]` | Extra volumes, e.g. a read-only volume with custom archives. |
| fullnameOverride | string | `""` |  |
| global.enablePriorityClass | bool | `false` |  |
| global.image | object | `{}` |  |
| global.rollingUpdate | object | `{}` |  |
| image.name | string | `"magda-region-tiles"` |  |
| keepAliveSeconds | int | `75` | Keep-alive timeout of client connections, in seconds. |
| livenessProbe.failureThreshold | int | `5` |  |
| livenessProbe.httpGet.path | string | `"/health"` |  |
| livenessProbe.httpGet.port | string | `"http"` |  |
| livenessProbe.periodSeconds | int | `20` |  |
| livenessProbe.timeoutSeconds | int | `5` |  |
| logLevel | string | `"warn,martin::srv::tiles::content=off,actix_web_prom=error"` | Martin's log filter (`RUST_LOG`). Martin logs a client error such as an out-of-range zoom at `error` level for each request; the default hides those request-level messages but keeps startup and source errors. |
| nameOverride | string | `""` |  |
| nodeSelector | object | `{}` |  |
| podAnnotations | object | `{}` |  |
| podDisruptionBudget.enabled | bool | `false` | Create a PodDisruptionBudget. Useful with more than one replica. |
| podDisruptionBudget.maxUnavailable | int | `1` |  |
| podDisruptionBudget.minAvailable | string | `""` |  |
| podSecurityContext.fsGroup | int | `65532` |  |
| podSecurityContext.runAsGroup | int | `65532` |  |
| podSecurityContext.runAsNonRoot | bool | `true` |  |
| podSecurityContext.runAsUser | int | `65532` |  |
| podSecurityContext.seccompProfile.type | string | `"RuntimeDefault"` |  |
| priorityClassName | string | `"magda-9"` |  |
| readinessProbe | object | `{"failureThreshold":3,"httpGet":{"path":"/STE_2021/0/0/0","port":"http"},"periodSeconds":10,"timeoutSeconds":2}` | Readiness probe. The default requests a real tile, so the pod is only ready when the archive can be read. Change the path if you replace the default sources. |
| replicas | int | `1` | Number of replicas. Replicas are stateless and serve identical content. |
| resources | object | `{"limits":{"memory":"256Mi"},"requests":{"cpu":"25m","memory":"64Mi"}}` | Resources of the Martin container. Measured on the bundled tiles (see bench/RESULTS.md): idle ~20 MiB anonymous memory, up to ~50 MiB under load; about 0.05-0.1 ms of CPU per tile. The kernel page cache of the archives (up to their 327 MB total) is charged to the pod but is reclaimable. |
| securityContext.allowPrivilegeEscalation | bool | `false` |  |
| securityContext.capabilities.drop[0] | string | `"ALL"` |  |
| securityContext.readOnlyRootFilesystem | bool | `true` |  |
| service.annotations | object | `{}` |  |
| service.httpPortName | string | `"http"` |  |
| service.labels | object | `{}` |  |
| service.name | string | `"region-tiles"` | Service name. MAGDA's gateway routes `/api/v0/region-tiles/` to `http://region-tiles:3000`. |
| service.nodePort | string | `""` |  |
| service.port | int | `3000` |  |
| service.targetPort | int | `3000` |  |
| service.type | string | `"ClusterIP"` |  |
| shutdownTimeoutSeconds | int | `5` | Seconds to finish in-flight requests after `SIGTERM`. Keep it below the pod's termination grace period. |
| sources | object | the eight bundled Australian boundary layers | Tile sources served by Martin: source ID => archive path in the container. The source ID is the first path segment of a tile URL (`/{sourceID}/{z}/{x}/{y}`) and the MVT layer name MAGDA's region mapping expects, so keep the default IDs unchanged. Paths ending in `.mbtiles` are served as MBTiles, all others as PMTiles. The default image bundles the eight archives below. To serve your own archives, mount them read-only with `extraVolumes` / `extraVolumeMounts` and list them here. Helm merges this map with the defaults: set a default source ID to `null` to stop serving it. Martin refuses to start if any listed archive is missing or can't be opened. |
| startupProbe.failureThreshold | int | `30` |  |
| startupProbe.httpGet.path | string | `"/health"` |  |
| startupProbe.httpGet.port | string | `"http"` |  |
| startupProbe.periodSeconds | int | `2` |  |
| startupProbe.timeoutSeconds | int | `2` |  |
| tolerations | list | `[]` |  |
| topologySpreadConstraints | list | `[]` | Pod topology spread constraints. |
| workerProcesses | int | `2` | Number of Martin HTTP worker threads. |

## Tile data

The archives aren't stored in Git. Each data version is a `data-v<version>` GitHub release holding the eight archives, `manifest.json` and `SHA256SUMS`; the image build downloads them and checks them against [data/SHA256SUMS](./data/SHA256SUMS).

### Packing the existing tiles

All layers except `CED_2021` were made by [boundary-tiles](https://github.com/magda-io/boundary-tiles/tree/magda) (`config-magda.json5`, tippecanoe v2.55.0) as a static tree of uncompressed `.pbf` files. [scripts/build_archives.sh](./scripts/build_archives.sh) packs such a tree without changing any tile:

```bash
# needs python3 and pmtiles v1.31.2 (https://github.com/protomaps/go-pmtiles/releases)
scripts/build_archives.sh /path/to/static-tiles build/release
# or only some layers, when build/release already holds the others:
scripts/build_archives.sh /path/to/static-tiles build/release CED_2021
```

1. `inventory.py` records every tile (coordinates, size, sha256), the counts per zoom, the property schema of a decoded sample and a digest of the whole tile set.
2. `import_existing_tiles.py` writes each layer to an MBTiles file: gzip level 9, TMS rows (`tile_row = 2^z - 1 - y`), metadata from tippecanoe's `metadata.json` plus attribution. Every tile is checked against the inventory as it's read.
3. `pmtiles convert` (v1.31.2) turns each MBTiles file into a PMTiles archive. It stores identical tiles once: 80% of the tiles repeat another one, mostly the inside of a large region.
4. `validate_tiles.py` reads every tile of every archive back, converts the coordinates to XYZ, removes the gzip encoding and compares it with the inventory: no tile may be missing, extra or different.
5. `make_manifest.py` writes `manifest.json`.

To publish a new data version: update `dataVersion` in [config/tilesets.json](./config/tilesets.json), run the script, copy `manifest.json` and `SHA256SUMS` into `data/`, create the `data-v<version>` release with the archives, `manifest.json` and `SHA256SUMS`, and update `DATA_VERSION` in the Dockerfile.

### Generating a layer

[scripts/generate](./scripts/generate) makes a layer from an ABS GeoPackage with pinned GDAL and tippecanoe versions. It repeats the steps and options of boundary-tiles: run on `LGA_2023`, it gives the original 139,788 tiles and the original region file byte for byte. `CED_2021` was made with it:

```bash
docker build -t region-tilegen scripts/generate
docker run --rm -v "$PWD/src:/src:ro" -v "$PWD/build/generated:/out" region-tilegen \
  /src/ASGS_Ed3_Non_ABS_Structures_GDA2020_updated_2023.zip CED_2021_AUST_GDA2020 CED_2021 /out
scripts/build_archives.sh build/generated/tiles build/release CED_2021
```

It also writes `regions/<LAYER>.ndjson`, the file MAGDA's region index loads from a [magda-regions](https://github.com/magda-io/magda-regions) release. The tiles and the region index must come from the same boundaries, so release both together and bump the region index version in MAGDA.

## Development

```bash
python3 tests/unit/test_scripts.py                              # script tests (pmtiles CLI on PATH for the PMTiles test)
docker build --build-arg DATA_SOURCE=local --build-context localdata=build/release/pmtiles -t magda-region-tiles:dev .
docker run --rm -p 3000:3000 magda-region-tiles:dev
BASE_URL=http://127.0.0.1:3000 python3 tests/integration/test_http.py
yarn helm-lint && yarn helm-docs
```

The benchmark harness (NGINX, Martin + MBTiles and Martin + PMTiles prototypes, k6 scenarios, image cost on a clean node) is in [bench/](./bench/).
