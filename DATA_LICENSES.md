# Data licences

The source code in this repository is licensed under the [Apache License 2.0](./LICENSE). That licence does **not** cover the boundary data, which keeps its publisher's licence below. The boundary data is in:

- the `data-v*` releases
- the default image (`/data`). The `-slim` image has none
- the sample tile `tests/fixtures/SA2_2021-12-3766-2459.pbf`

## Australian Bureau of Statistics (ABS)

All eight layers are ABS data:

- ASGS Edition 3 Main Structure, July 2021: `STE_2021`, `SA1_2021`, `SA2_2021`, `SA3_2021`, `SA4_2021`
- ASGS Edition 3 Non ABS Structures, updated 2023: `LGA_2023`, `CED_2021`, `POA_2021`

**Source:** [ASGS Edition 3 digital boundary files](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3/jul2021-jun2026/access-and-downloads/digital-boundary-files) (GeoPackage, GDA2020): `ASGS_2021_MAIN_STRUCTURE_GPKG_GDA2020.zip` and `ASGS_Ed3_Non_ABS_Structures_GDA2020_updated_2023.zip`.

**Licence:** [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). The download page states: "Copyright Commonwealth of Australia administered by the ABS. Unless otherwise noted, content is licensed under a Creative Commons Attribution 4.0 International licence."

**Attribution:** © Commonwealth of Australia (Australian Bureau of Statistics), Australian Statistical Geography Standard (ASGS) Edition 3. See [How to cite ABS sources](https://www.abs.gov.au/how-cite-abs-sources).

**Changes made:** the boundaries were reprojected to Web Mercator, simplified for lower zoom levels and cut into vector tiles with tippecanoe. A `FID` property was added to each feature. No other attribute was changed.

`CED_2021` is the ABS's version of the Commonwealth electoral divisions. The ABS builds it from its Mesh Blocks, so it approximates the boundaries set by the Australian Electoral Commission. The ABS says to use it for statistical purposes only: don't use it to decide which electorate an address is in.

## If you share or display the data

CC BY 4.0 lets you use, change and share the data, including commercially. When you share it, credit the ABS, link to the licence and say what was changed: keeping this file with the data does that. When you show the boundaries on a map, show a short credit such as "Boundaries © ABS" with a link to these details. MAGDA's region map does this by default.

The `attribution` in each archive and in [data/manifest.json](./data/manifest.json) holds the short attribution of each layer.
