"""Regenerate the skill's pinned CT subset and country list from local sources.

The CT subset keeps the TSPARMCD/TSPARM codelists, DICTNAM (for TSVCDREF) and
every response codelist named by a parameter card. The country list is read
from the user-supplied UN Statistics Division workbook of ISO alpha-3 codes.

    uv run --locked python skill/ts-domain/scripts/build_ct_subset.py \
      --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
      --countries data/standards/local/country_code_web.xls
"""

import argparse
import csv
import io
import json
from pathlib import Path

from ts_reference import REFERENCE, load_cards, read_nci_terminology, sha256_file

STRUCTURAL = {"C66738": "TSPARMCD", "C67152": "TSPARM", "C66788": "DICTNAM"}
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
    import xlrd

    sheet = xlrd.open_workbook(path).sheet_by_index(0)
    header = sheet.row_values(2)
    if header != ["Country or area name", "ISO ALPHA-3 code"]:
        raise ValueError(f"unexpected country header {header}")
    rows = []
    for index in range(3, sheet.nrows):
        name, alpha3 = (str(v).strip() for v in sheet.row_values(index)[:2])
        if not alpha3:
            continue
        if len(alpha3) != 3 or not alpha3.isalpha() or not alpha3.isupper():
            raise ValueError(f"row {index + 1}: invalid alpha-3 {alpha3!r}")
        rows.append({"alpha3": alpha3, "name": name})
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
    write_csv(country_path, countries, ["alpha3", "name"])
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
            "title": "UN Statistics Division, Countries or areas and their codes "
            "(ISO 3166-1 alpha-3), workbook created 2008-02-01",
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
