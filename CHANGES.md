# CHANGES

## Unreleased

- Remove the chart's `appVersion`, which wasn't updated by a release: the resources of chart 1.0.0 have the label `app.kubernetes.io/version: 1.0.0-alpha.0`

## 1.0.0

- Martin 2.1.0 serving the eight MAGDA region boundary layers (`STE_2021`, `SA1_2021`, `SA2_2021`, `SA3_2021`, `SA4_2021`, `LGA_2023`, `CED_2021`, `POA_2021`) from bundled PMTiles archives (data version 1.0.0). Seven layers are the static tiles of `tiles.magda.io`, repacked without re-tiling
- `CED_2021`: the ABS version of the 2021 Commonwealth electoral divisions (CC BY 4.0). It replaces the AEC-sourced `ELB_2021` of `tiles.magda.io`, so every bundled layer has the same open licence
- Scripts to generate a layer from an ABS GeoPackage, and to inventory, pack, validate and describe (manifest) the tile data
- `scripts/build_data.sh` and the "Build tile data" workflow rebuild all tile data from the ABS downloads, and `docs/` describes how to release the data and the service
- Helm chart `magda-region-tiles` (OCI: `oci://ghcr.io/magda-io/charts`)
- `-slim` image without bundled data, for custom archives
- Benchmark of NGINX, Martin + MBTiles and Martin + PMTiles on the real tile set (`bench/`)
