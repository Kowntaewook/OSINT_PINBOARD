"""Build the bundled offline city index from GeoNames' downloadable dumps.

Usage: python scripts/build_place_index.py cities15000.zip admin1CodesASCII.txt countryInfo.txt
Data: https://download.geonames.org/export/dump/ (CC BY 4.0)
"""

from __future__ import annotations

import csv
import gzip
import io
import sys
from pathlib import Path
from zipfile import ZipFile


def main() -> None:
    cities_zip, admin_path, country_path = map(Path, sys.argv[1:4])
    admin = {}
    for line in admin_path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            admin[parts[0]] = parts[2] or parts[1]
    countries = {}
    for line in country_path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("#"):
            parts = line.split("\t")
            if len(parts) >= 5:
                countries[parts[0]] = parts[4]

    output = Path(__file__).resolve().parents[1] / "osint_pinboard" / "data" / "cities15000.tsv.gz"
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(cities_zip) as archive:
        with archive.open("cities15000.txt") as source, output.open("wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, mtime=0) as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                    writer = csv.writer(text, delimiter="\t", lineterminator="\n")
                    for raw in source:
                        fields = raw.decode("utf-8").rstrip("\r\n").split("\t")
                        code = fields[8]
                        writer.writerow((fields[0], fields[2] or fields[1], fields[4], fields[5],
                                         admin.get(f"{code}.{fields[10]}", ""), countries.get(code, code)))
    print(f"Wrote {output}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("Usage: build_place_index.py cities15000.zip admin1CodesASCII.txt countryInfo.txt")
    main()
