# CHANGES

## 1.0.0

- Martin 2.1.0 serving the eight MAGDA region boundary layers (`STE_2021`, `SA1_2021`, `SA2_2021`, `SA3_2021`, `SA4_2021`, `LGA_2023`, `ELB_2021`, `POA_2021`) from bundled PMTiles archives (data version 1.0.0), repacked from the static tiles of `tiles.magda.io` without re-tiling
- Scripts to inventory, pack, validate and describe (manifest) the tile data
- Helm chart `magda-region-tiles` (OCI: `oci://ghcr.io/magda-io/charts`)
- `-slim` image without bundled data, for custom archives
- Benchmark of NGINX, Martin + MBTiles and Martin + PMTiles on the real tile set (`bench/`)
