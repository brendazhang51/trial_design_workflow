"""Regenerate the skill's pinned CT subset and country list from local sources.

The CT subset keeps the TSPARMCD/TSPARM codelists, DICTNAM (for TSVCDREF) and
every response codelist named by a parameter card. The country list is read
from Debian iso-codes `data/iso_3166-1.json` at a pinned release tag, which
tracks ISO 3166-1.

    uv run --locked python skill/ts-domain/scripts/build_ct_subset.py \
      --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
      --countries data/standards/local/iso-codes-v4.20.1/iso_3166-1.json
"""

import argparse
import csv
import io
import json
import re
from pathlib import Path

from ts_reference import REFERENCE, load_cards, read_nci_terminology, sha256_file

STRUCTURAL = {"C66738": "TSPARMCD", "C67152": "TSPARM", "C66788": "DICTNAM"}
ISO_CODES_URL = (
    "https://salsa.debian.org/iso-codes-team/iso-codes/-/raw/v4.20.1/data/iso_3166-1.json"
)
COUNTRY_KEYS = {
    "alpha3": "alpha_3",
    "name": "name",
    "common_name": "common_name",
    "official_name": "official_name",
}
CT_COLUMNS = [
    "codelist",
    "codelist_name",
    "extensible",
    "code",
    "submission_value",
    "synonyms",
    "preferred_term",
]


def ct_rows(path: Path, codelists: set[str]):
    from openpyxl import load_workbook

    sheet = load_workbook(path, read_only=True)["Terminology"]
    extensible = {}
    terms = read_nci_terminology(path, codelists)
    for code, parent, flag, *_ in sheet.iter_rows(min_row=2, values_only=True):
        if parent is None and code in codelists:
            extensible[code] = flag
    missing = sorted(codelists - terms.keys())
    if missing:
        raise ValueError(f"codelists not in CT source: {', '.join(missing)}")
    releases = {t["release"] for rows in terms.values() for t in rows}
    if len(releases) != 1:
        raise ValueError(f"expected one CT release, found {sorted(releases)}")
    rows = [
        {
            "codelist": codelist,
            "codelist_name": term["codelist_name"],
            "extensible": extensible[codelist],
            "code": term["code"],
            "submission_value": term["value"],
            "synonyms": term["synonyms"] or "",
            "preferred_term": term["preferred_term"] or "",
        }
        for codelist, items in terms.items()
        for term in items
    ]
    rows.sort(key=lambda r: (r["codelist"], r["submission_value"], r["code"]))
    return releases.pop().removeprefix("SDTM CT "), rows


def country_rows(path: Path):
    entries = json.loads(path.read_text(encoding="utf-8"))["3166-1"]
    rows = []
    for entry in entries:
        alpha3 = entry["alpha_3"]
        if not re.fullmatch(r"[A-Z]{3}", alpha3):
            raise ValueError(f"invalid alpha-3 {alpha3!r}")
        rows.append({column: entry.get(key, "") for column, key in COUNTRY_KEYS.items()})
    codes = [r["alpha3"] for r in rows]
    if len(set(codes)) != len(codes):
        raise ValueError("duplicate alpha-3 codes in country source")
    return sorted(rows, key=lambda r: r["alpha3"])


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ct", type=Path, required=True)
    parser.add_argument("--countries", type=Path, required=True)
    parser.add_argument("--cards", type=Path, default=REFERENCE / "parameters.yaml")
    parser.add_argument("--output", type=Path, default=REFERENCE)
    args = parser.parse_args(argv)
    codelists = set(STRUCTURAL) | {c.codelist for c in load_cards(args.cards) if c.codelist}
    release, terms = ct_rows(args.ct, codelists)
    countries = country_rows(args.countries)
    ct_path = args.output / "ct" / f"sdtm-ct-{release}.csv"
    ct_path.parent.mkdir(parents=True, exist_ok=True)
    write_csv(ct_path, terms, CT_COLUMNS)
    country_path = args.output / "iso3166-alpha3.csv"
    write_csv(country_path, countries, list(COUNTRY_KEYS))
    sources = {
        "ct": {
            "release": release,
            "source_filename": args.ct.name,
            "source_sha256": sha256_file(args.ct),
            "file": ct_path.relative_to(args.output).as_posix(),
            "sha256": sha256_file(ct_path),
            "codelists": sorted(codelists),
        },
        "countries": {
            "title": "Debian iso-codes v4.20.1 (2026-01-01), ISO 3166-1",
            "source_url": ISO_CODES_URL,
            "retrieved": "2026-12-16",
            "source_filename": args.countries.name,
            "source_sha256": sha256_file(args.countries),
            "file": country_path.name,
            "sha256": sha256_file(country_path),
            "count": len(countries),
        },
    }
    (args.output / "sources.json").write_text(json.dumps(sources, indent=2) + "\n")
    print(f"CT {release}: {len(terms)} terms in {len(codelists)} codelists; "
          f"{len(countries)} countries")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
