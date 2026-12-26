# Releasing

This repository has two kinds of release, each with its own version:

| Release   | Tag           | Contains                                      | When                                             |
| --------- | ------------- | --------------------------------------------- | ------------------------------------------------ |
| Service   | `v1.0.0`      | Docker images and the Helm chart, on ghcr.io  | Any change to the service, chart or bundled data |
| Tile data | `data-v1.0.0` | The PMTiles archives, as GitHub release files | Only when the boundaries change                  |

The archives aren't in Git. The image build downloads them from the data release and checks them against [data/SHA256SUMS](../../data/SHA256SUMS), so new data must be released before a service release that uses it.

## Release the service

1. Update [CHANGES.md](../../CHANGES.md) and merge everything into `main`. Check that the "Main CI Workflow" passes there.
2. Run the "set-version" workflow on `main` with the new version, e.g. `v1.0.1`. It updates `package.json`, the chart and the README, and pushes a commit.
3. Create a GitHub release on that commit with the same version as the tag, e.g. `v1.0.1`. For a pre-release such as `v1.1.0-alpha.0`, tick "Set as a pre-release".
4. The "CI Release Helm Chart" workflow publishes:
   - `ghcr.io/magda-io/magda-region-tiles:<version>` (with data) and `:<version>-slim` (without), for amd64 and arm64
   - the chart `oci://ghcr.io/magda-io/charts/magda-region-tiles`
5. To use it in MAGDA, update the version in `deploy/helm/magda-core/Chart.yaml` and run `helm dep up` there.

A package that's published for the first time may be private. Make it public in its settings on GitHub.

## Release new tile data

For example, for new electoral divisions or local government areas.

Region IDs and boundaries must match MAGDA's region index. Plan the change together with [magda-regions](https://github.com/magda-io/magda-regions) and MAGDA (step 6).

1. **Find the source file** on the [ABS download page](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files): a GeoPackage, GDA2020. Check that its licence is still CC BY 4.0. In [config/sources.json](../../config/sources.json), set the download URL, its SHA-256, and the table name of each layer in it. `sqlite3 <file>.gpkg "select table_name from gpkg_contents"` lists the tables.
2. **Describe the layer** in [config/tilesets.json](../../config/tilesets.json) and raise `dataVersion`. Update DATA_LICENSES.md too.

   Give a new vintage a new source ID (`LGA_2025`, not `LGA_2023` with new content): tile URLs have no version, so browsers may still have the old tiles. If a source ID changes, also change it in `config/martin.yaml`, `deploy/magda-region-tiles/values.yaml`, `README.md.gotmpl` and `tests/integration/test_http.py`.

3. **Build the data.** Push the branch, then run the "Build tile data" workflow on it. It puts the files in a **draft** release `data-v<dataVersion>`. If that version is already published, the workflow only checks that the build gives the same tiles.
4. **Review and publish the draft.** Look at the counts in `manifest.json`, then publish the release. Don't replace files in a published data release: released images were built from them. Raise the version instead.
5. **Use the new data** in the branch:

   ```bash
   gh release download data-v<dataVersion> -p manifest.json -p SHA256SUMS -D data --clobber
   ```

   Set `DATA_VERSION` in the [Dockerfile](../../Dockerfile), update the hashes in `tests/fixtures/sample-tiles.json` for the changed layers, commit and push. CI then builds the image with the new data and checks every tile. Merge, and [release the service](#release-the-service).

6. **Update the region index**, if a layer was added or its boundaries changed:
   - Release the layer's `.ndjson` in `magda-regions`. It's in the workflow run's `region-files` artifact, kept for 14 days.
   - In MAGDA, update `regionSources` and the region index version in `common.conf`, `regionMapping.json`, and `gateway.regionTiles.sources`.

### Build the data on your own machine

The workflow runs this script, which works the same locally:

```bash
# needs docker, python3, curl and pmtiles v1.31.2 (https://github.com/protomaps/go-pmtiles/releases)
scripts/build_data.sh build/data
```

The archives, `SHA256SUMS` and `manifest.json` are then in `build/data`, and the region files in `build/data/regions`. To rebuild one layer when `build/data` already has the others: `scripts/build_data.sh build/data CED_2021`.

### How the data is built

`scripts/build_data.sh` downloads and checks the source files, then runs, for each layer:

1. `scripts/generate/generate_layer.sh`, in a container with GDAL 3.9.0 and tippecanoe 2.55.0: converts the ABS table to GeoJSON in WGS 84, adds a sequential `FID`, and cuts it into a folder of `.pbf` tiles, zoom 0–12. These are the steps and options of [boundary-tiles](https://github.com/magda-io/boundary-tiles/tree/magda), which made the original tiles.
2. `scripts/build_archives.sh`, which packs the tiles without changing them:
   - `inventory.py` records every tile (coordinates, size, sha256), the counts per zoom, the property schema of a decoded sample and a digest of the whole tile set.
   - `import_existing_tiles.py` writes each layer to an MBTiles file: gzip level 9, TMS rows (`tile_row = 2^z - 1 - y`), metadata from tippecanoe's `metadata.json` plus attribution. Every tile is checked against the inventory as it's read.
   - `pmtiles convert` (v1.31.2) turns each MBTiles file into a PMTiles archive. It stores identical tiles once: 80% of the tiles repeat another one, mostly the inside of a large region.
   - `validate_tiles.py` reads every tile of every archive back, converts the coordinates to XYZ, removes the gzip encoding and compares it with the inventory: no tile may be missing, extra or different.
   - `make_manifest.py` writes `manifest.json`.

`build_archives.sh` also works on its own with a tile folder you already have: `scripts/build_archives.sh <tiles> <out-dir> [LAYER...]`.

### What the build needs

Measured for all eight layers on a standard GitHub runner (4 CPUs, 16 GB), which is free for public repositories:

|          |                                                                                                         |
| -------- | ------------------------------------------------------------------------------------------------------- |
| Time     | 10–17 minutes. About 12 on an Apple silicon Mac. The slowest layer, `SA1_2021`, takes about 1.5 minutes |
| Memory   | about 1.5 GB                                                                                            |
| Disk     | about 9 GB, and 1.2 million files                                                                       |
| Download | 1.1 GB from the ABS and the source release                                                              |

### If a download fails

The ABS removes older files when it publishes an update. The 2023 file used here is gone from its website, so a copy is kept in the [data-source-asgs-ed3-2023](https://github.com/magda-io/magda-region-tiles/releases/tag/data-source-asgs-ed3-2023) release.

The build stops if a file is missing or its checksum changed. A newer ABS file isn't a drop-in replacement, even for the same vintage: the 2025 file has the same 2021 and 2023 layers, but gives tiles that aren't byte-for-byte the same. To use it, treat it as new data.

### Reproducibility

GDAL, tippecanoe and pmtiles are pinned, and the source files are checked by SHA-256. A rebuild gives the same tiles as the release. The archives themselves can differ in size and checksum, because they depend on the gzip library and hold the build's command line. To compare a build with the released data:

```bash
python3 scripts/validate_tiles.py --content-only data/manifest.json build/data/pmtiles/*.pmtiles
```
