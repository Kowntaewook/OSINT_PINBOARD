# Offline nearby city index

`cities15000.tsv.gz` is derived from GeoNames `cities15000.zip`,
`admin1CodesASCII.txt`, and `countryInfo.txt`, downloaded on 2026-12-03 from
https://download.geonames.org/export/dump/. The data is provided by
[GeoNames](https://www.geonames.org/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
It was filtered to the ID, ASCII city name, coordinates, region, and country.
Run `scripts/build_place_index.py` with those three source files to refresh it.

The app reports the nearest *listed city center* and its distance. This is a
geographic orientation aid, not an address, administrative containment claim,
or evidence that a photo was taken there.
