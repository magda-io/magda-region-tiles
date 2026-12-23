# Data licences

The source code in this repository is licensed under the [Apache License 2.0](./LICENSE). That licence does **not** cover the boundary data bundled in the images and published in the `data-v*` releases. The data keeps its publishers' licences below.

The tiles are derived works: the publishers' boundaries were reprojected to Web Mercator, simplified for lower zoom levels and cut into vector tiles with tippecanoe (by [boundary-tiles](https://github.com/magda-io/boundary-tiles/tree/magda), `config-magda.json5`). A `FID` property was added to each feature. No other attribute was changed.

## Australian Bureau of Statistics (ABS)

Layers: `STE_2021`, `SA1_2021`, `SA2_2021`, `SA3_2021`, `SA4_2021` (ASGS Edition 3 Main Structure, July 2021) and `LGA_2023`, `POA_2021` (ASGS Edition 3 Non ABS Structures, updated 2023).

- Source: [ASGS Edition 3 digital boundary files](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files) (GeoPackage, GDA2020): `ASGS_2021_MAIN_STRUCTURE_GPKG_GDA2020.zip` and `ASGS_Ed3_Non_ABS_Structures_GDA2020_updated_2023.zip`.
- Licence: [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). The download page states: "Copyright Commonwealth of Australia administered by the ABS. Unless otherwise noted, content is licensed under a Creative Commons Attribution 4.0 International licence."
- Attribution: © Commonwealth of Australia (Australian Bureau of Statistics), Australian Statistical Geography Standard (ASGS) Edition 3. See [How to cite ABS sources](https://www.abs.gov.au/how-cite-abs-sources).

## Australian Electoral Commission (AEC)

Layer: `ELB_2021`.

- Source: [Commonwealth electoral divisions as at 2 August 2021](https://data.gov.au/data/dataset/commonwealth-electoral-divisions-as-at-2-august-2021) (`2021-cwlth_electoral_boundaries_esri.zip`, `2021_ELB_region.shp`), data.gov.au.
- Licence: **to be confirmed.** The data.gov.au record lists its licence as "Other". The [AEC copyright page](https://www.aec.gov.au/footer/Copyright.htm) applies Creative Commons Attribution 4.0 International to material on the AEC website, except AEC maps and third-party content, and asks that use not imply any connection with or endorsement by the AEC.
- Attribution: © Commonwealth of Australia (Australian Electoral Commission).

## Notice

The tile metadata (`attribution` in each archive and in [data/manifest.json](./data/manifest.json)) carries the short attribution of each layer. Deployments that display these boundaries should show the attribution where practical.
