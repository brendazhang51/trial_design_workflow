"""Read the CDISC SDTM CT file the user uploaded, for a release the skill does not bundle.

The skill bundles one release (reference/ct/). For another release the user supplies
the NCI EVS or CDISC Library "SDTM Terminology" file (.txt or .xlsx). This module
works out which release the file is, keeps the codelists the parameter cards need and
records the file's hash. It never uses the network, matches nothing fuzzily, and
refuses a file whose release is unknown or contradicts study_config.yaml.
"""

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

from ts_reference import sha256_file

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
HEADER = {  # NCI EVS column name -> our column
    "Code": "code",
    "Codelist Code": "codelist",
    "Codelist Extensible (Yes/No)": "extensible",
    "Codelist Name": "codelist_name",
    "CDISC Submission Value": "submission_value",
    "CDISC Synonym(s)": "synonyms",
    "NCI Preferred Term": "preferred_term",
}
STANDARD = "Standard and Date"  # e.g. "SDTM CT 2026-09-25"; not in every file
RELEASE = re.compile(r"\d{4}-\d{2}-\d{2}")
WHICH_FILE = (
    "Give the CDISC SDTM Terminology file of the study's CT release "
    "(NCI EVS or CDISC Library, .txt or .xlsx)."
)


class CTFileError(ValueError):
    """The uploaded CT file cannot be used; the message says which file to give."""


@dataclass(frozen=True)
class CTSubset:
    release: str
    rows: list[dict]
    missing: tuple[str, ...]
    manifest: dict

    @property
    def csv_text(self) -> str:
        return csv_text(self.rows)


def csv_text(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CT_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def unquote(cell: str) -> str:
    """Undo spreadsheet-style quoting; a quotation mark inside a cell stays as it is."""
    if len(cell) > 1 and cell[0] == cell[-1] == '"':
        return cell[1:-1].replace('""', '"')
    return cell


def txt_records(path: Path) -> list[list[str]]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CTFileError(f"{path.name} is not UTF-8 text. {WHICH_FILE}") from exc
    lines = [line for line in text.split("\n") if line.strip()]
    records = [[unquote(cell) for cell in line.rstrip("\r").split("\t")] for line in lines]
    for number, record in enumerate(records[1:], start=2):
        if len(record) > len(records[0]) or len(record) < 5:
            raise CTFileError(f"{path.name} line {number} does not fit the header. {WHICH_FILE}")
    return records


def xlsx_records(path: Path) -> list[list[str]]:
    from zipfile import BadZipFile

    from openpyxl import load_workbook

    try:
        workbook = load_workbook(path, read_only=True)
    except (BadZipFile, KeyError, OSError) as exc:
        raise CTFileError(f"{path.name} is not a readable .xlsx workbook. {WHICH_FILE}") from exc
    if "Terminology" not in workbook.sheetnames:
        raise CTFileError(f"{path.name} has no 'Terminology' sheet. {WHICH_FILE}")
    rows = workbook["Terminology"].iter_rows(values_only=True)
    return [["" if cell is None else str(cell) for cell in row] for row in rows]


def read_source(path: Path) -> tuple[list[dict], set[str]]:
    """Rows in our columns, and every standard the file states, e.g. SDTM CT 2026-09-25."""
    readers = {".txt": txt_records, ".xlsx": xlsx_records}
    if path.suffix.lower() not in readers:
        raise CTFileError(f"{path.name} is not a .txt or .xlsx file. {WHICH_FILE}")
    if not path.is_file():
        raise CTFileError(f"CT file {path} does not exist. {WHICH_FILE}")
    header, *records = readers[path.suffix.lower()](path) or [[]]
    absent = sorted(set(HEADER) - set(header))
    if absent or not records:
        detail = f"missing columns: {', '.join(absent)}" if absent else "no terms"
        raise CTFileError(f"{path.name} is not an SDTM Terminology file ({detail}). {WHICH_FILE}")
    raw = [dict(zip(header, record, strict=False)) for record in records]
    rows = [{key: r.get(column, "") for column, key in HEADER.items()} for r in raw]
    stated = {r[STANDARD].strip() for r in raw if r.get(STANDARD, "").strip()}
    return rows, stated


def find_release(path: Path, stated: set[str], user_release: str | None) -> tuple[str, str]:
    """The file's release and how it is known: its content, its name, then the user."""
    if stated:
        match = re.fullmatch(r"SDTM CT (\d{4}-\d{2}-\d{2})", next(iter(stated)))
        if len(stated) > 1 or not match:
            found = ", ".join(sorted(stated)[:3])
            raise CTFileError(f"{path.name} is not one SDTM CT release: {found}. {WHICH_FILE}")
        release, source = match[1], "release stated in the file"
    elif named := set(RELEASE.findall(path.name)):
        if len(named) > 1:
            raise CTFileError(f"{path.name} names several dates; state one ct_release")
        release, source = named.pop(), "release date in the file name"
    elif user_release:
        release, source = user_release, "release stated by user"
    else:
        raise CTFileError(f"{path.name} does not say which CT release it is; state ct_release")
    if user_release and user_release != release:
        raise CTFileError(
            f"ct_release is {user_release}, but {path.name} is CT {release} ({source}). "
            f"Give the {user_release} file or correct ct_release."
        )
    return release, source


def subset(rows: list[dict], codelists: set[str]) -> tuple[list[dict], tuple[str, ...]]:
    """Terms of the wanted codelists, and the codelists this release does not have."""
    heads = {r["code"]: r for r in rows if not r["codelist"]}
    keep = [
        r | {"extensible": heads.get(r["codelist"], r)["extensible"]}
        for r in rows
        if r["codelist"] in codelists
    ]
    present = {r["codelist"] for r in keep}
    if absent := sorted(STRUCTURAL.keys() - present):
        names = ", ".join(f"{code} {STRUCTURAL[code]}" for code in absent)
        raise CTFileError(f"The CT file lacks the codelists every TS needs: {names}. {WHICH_FILE}")
    keep.sort(key=lambda r: (r["codelist"], r["submission_value"], r["code"]))
    return keep, tuple(sorted(codelists - present))


def load_ct(path: Path, codelists: set[str], user_release: str | None = None) -> CTSubset:
    codelists = codelists | STRUCTURAL.keys()
    rows, stated = read_source(path)
    release, release_source = find_release(path, stated, user_release)
    terms, missing = subset(rows, codelists)
    manifest = {
        "release": release,
        "release_source": release_source,
        "source_filename": path.name,
        "source_sha256": sha256_file(path),
        "file": f"sdtm-ct-{release}.csv",
        "sha256": hashlib.sha256(csv_text(terms).encode()).hexdigest(),
        "codelists": sorted(codelists - set(missing)),
        "missing_codelists": list(missing),
        "terms": len(terms),
    }
    return CTSubset(release, terms, missing, manifest)


def write_subset(ct: CTSubset, folder: Path) -> Path:
    """Write the searchable subset and its manifest; the same file gives the same bytes."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ct.manifest["file"]
    target.write_bytes(ct.csv_text.encode())
    manifest = json.dumps(ct.manifest, indent=2) + "\n"
    target.with_suffix(".json").write_bytes(manifest.encode())
    return target
